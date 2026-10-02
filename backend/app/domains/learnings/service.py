from collections import Counter, defaultdict
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.learnings.models import Learning, LearningEvidence
from app.domains.learnings.schemas import EvidenceCreate, LearningCreate, LearningStatus

POLARITIES = ("followed", "drifted", "noticed")
_UPDATABLE_LEARNING_FIELDS = frozenset(
    {"title", "lesson", "trigger_pattern", "reframe", "jarvis_reminder", "tags", "status"}
)
_UPDATABLE_EVIDENCE_FIELDS = frozenset({"occurred_on", "polarity", "summary", "quote"})


def _empty_counts() -> dict[str, int]:
    return {p: 0 for p in POLARITIES}


async def list_learnings(
    db: AsyncSession, user_id: str, status: LearningStatus | None = "active"
) -> list[tuple[Learning, dict[str, int]]]:
    stmt = select(Learning).where(Learning.user_id == user_id)
    if status is not None:
        stmt = stmt.where(Learning.status == status)
    stmt = stmt.order_by(Learning.updated_at.desc())
    result = await db.execute(stmt)
    learnings = list(result.scalars().all())
    counts = await evidence_counts(db, user_id, [learning.id for learning in learnings])
    return [(learning, counts.get(learning.id, _empty_counts())) for learning in learnings]


async def evidence_counts(
    db: AsyncSession, user_id: str, learning_ids: list[str]
) -> dict[str, dict[str, int]]:
    if not learning_ids:
        return {}
    result = await db.execute(
        select(
            LearningEvidence.learning_id,
            LearningEvidence.polarity,
            func.count(LearningEvidence.id),
        )
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id.in_(learning_ids),
        )
        .group_by(LearningEvidence.learning_id, LearningEvidence.polarity)
    )
    by_learning: dict[str, Counter[str]] = {}
    for learning_id, polarity, count in result.all():
        by_learning.setdefault(learning_id, Counter())[polarity] = count
    return {
        learning_id: {p: by_learning.get(learning_id, Counter()).get(p, 0) for p in POLARITIES}
        for learning_id in learning_ids
    }


async def get_learning(db: AsyncSession, user_id: str, learning_id: str) -> Learning | None:
    result = await db.execute(
        select(Learning).where(Learning.id == learning_id, Learning.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def get_learning_detail(
    db: AsyncSession, user_id: str, learning_id: str
) -> tuple[Learning, dict[str, int], list[LearningEvidence]] | None:
    learning = await get_learning(db, user_id, learning_id)
    if learning is None:
        return None
    counts = await evidence_counts(db, user_id, [learning.id])
    result = await db.execute(
        select(LearningEvidence)
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id == learning.id,
        )
        .order_by(LearningEvidence.occurred_on.desc(), LearningEvidence.created_at.desc())
    )
    return learning, counts.get(learning.id, _empty_counts()), list(result.scalars().all())


async def list_evidence_in_range(
    db: AsyncSession, user_id: str, *, start: date, end: date
) -> list[tuple[LearningEvidence, Learning]]:
    """Every piece of evidence the user logged between ``start`` and ``end`` (inclusive).

    Spans all of the user's learnings, archived or not, so a progress calendar can
    mark history that predates a lesson's archive.
    """
    result = await db.execute(
        select(LearningEvidence, Learning)
        .join(Learning, Learning.id == LearningEvidence.learning_id)
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.occurred_on >= start,
            LearningEvidence.occurred_on <= end,
        )
        .order_by(LearningEvidence.occurred_on.desc(), LearningEvidence.created_at.desc())
    )
    return [(evidence, learning) for evidence, learning in result.all()]


async def create_learning(db: AsyncSession, user_id: str, data: dict) -> Learning:
    learning = Learning(user_id=user_id, **data)
    db.add(learning)
    await db.flush()
    await db.refresh(learning)
    write_effect(EffectResource.learnings)
    return learning


async def materialize_learning_suggestion(
    db: AsyncSession,
    user_id: str,
    data: dict,
    input_source_id: str | None = None,
) -> Learning:
    payload = dict(data)
    tags = payload.get("tags")
    if tags is None:
        payload.pop("tags", None)
    elif isinstance(tags, str):
        stripped = tags.strip()
        payload["tags"] = [stripped] if stripped else []
    validated = LearningCreate.model_validate(payload)
    validated_data = validated.model_dump()
    if input_source_id is not None:
        existing = await db.scalar(
            select(Learning).filter_by(
                user_id=user_id,
                input_source_id=input_source_id,
                **validated_data,
            )
        )
        if existing is not None:
            return existing
        validated_data["input_source_id"] = input_source_id
    return await create_learning(db, user_id, validated_data)


async def update_learning(db: AsyncSession, learning: Learning, data: dict) -> Learning:
    if not data:
        return learning
    for key, value in data.items():
        if key not in _UPDATABLE_LEARNING_FIELDS:
            continue
        setattr(learning, key, value)
    await db.flush()
    await db.refresh(learning)
    write_effect(EffectResource.learnings)
    return learning


async def archive_learning(db: AsyncSession, learning: Learning) -> Learning:
    learning.status = "archived"
    await db.flush()
    await db.refresh(learning)
    write_effect(EffectResource.learnings)
    return learning


async def create_evidence(
    db: AsyncSession, user_id: str, learning_id: str, data: dict
) -> LearningEvidence:
    evidence = LearningEvidence(user_id=user_id, learning_id=learning_id, **data)
    db.add(evidence)
    await _touch_learning(db, learning_id)
    await db.flush()
    await db.refresh(evidence)
    write_effect(EffectResource.learnings)
    return evidence


async def materialize_learning_evidence_suggestion(
    db: AsyncSession,
    user_id: str,
    data: dict,
    *,
    input_source_id: str | None = None,
    fallback_date: date | None = None,
) -> LearningEvidence:
    payload = dict(data)
    learning_id = payload.pop("learning_id", None)
    if not payload.get("occurred_on"):
        if fallback_date is None:
            raise ValueError("occurred_on is required for learning evidence")
        payload["occurred_on"] = fallback_date
    if input_source_id is not None:
        payload["input_source_id"] = input_source_id
    if not learning_id:
        raise ValueError("learning_id is required for learning evidence")
    validated = EvidenceCreate.model_validate(payload)
    return await create_evidence(db, user_id, learning_id, validated.model_dump())


async def get_evidence(
    db: AsyncSession, user_id: str, learning_id: str, evidence_id: str
) -> LearningEvidence | None:
    result = await db.execute(
        select(LearningEvidence).where(
            LearningEvidence.id == evidence_id,
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id == learning_id,
        )
    )
    return result.scalar_one_or_none()


async def update_evidence(
    db: AsyncSession, evidence: LearningEvidence, data: dict
) -> LearningEvidence:
    if not data:
        return evidence
    for key, value in data.items():
        if key not in _UPDATABLE_EVIDENCE_FIELDS:
            continue
        setattr(evidence, key, value)
    await _touch_learning(db, evidence.learning_id)
    await db.flush()
    await db.refresh(evidence)
    write_effect(EffectResource.learnings)
    return evidence


async def delete_evidence(db: AsyncSession, evidence: LearningEvidence) -> None:
    await _touch_learning(db, evidence.learning_id)
    await db.delete(evidence)
    await db.flush()
    write_effect(EffectResource.learnings)


async def active_learnings_context(
    db: AsyncSession, user_id: str, limit: int | None = 8
) -> list[dict]:
    stmt = (
        select(Learning)
        .where(Learning.user_id == user_id, Learning.status == "active")
        .order_by(Learning.updated_at.desc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    result = await db.execute(stmt)
    learnings = list(result.scalars().all())
    if not learnings:
        return []

    learning_ids = [learning.id for learning in learnings]
    ranked_evidence = (
        select(
            LearningEvidence.id.label("id"),
            func.row_number()
            .over(
                partition_by=LearningEvidence.learning_id,
                order_by=(
                    LearningEvidence.occurred_on.desc(),
                    LearningEvidence.created_at.desc(),
                ),
            )
            .label("rank"),
        )
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id.in_(learning_ids),
        )
        .subquery()
    )
    evidence_result = await db.execute(
        select(LearningEvidence)
        .join(ranked_evidence, LearningEvidence.id == ranked_evidence.c.id)
        .where(ranked_evidence.c.rank <= 3)
        .order_by(
            LearningEvidence.learning_id,
            LearningEvidence.occurred_on.desc(),
            LearningEvidence.created_at.desc(),
        )
    )
    recent_by_learning: dict[str, list[dict]] = defaultdict(list)
    for evidence in evidence_result.scalars().all():
        items = recent_by_learning[evidence.learning_id]
        items.append(
            {
                "polarity": evidence.polarity,
                "summary": evidence.summary,
                "occurred_on": evidence.occurred_on.isoformat(),
            }
        )

    return [
        {
            "id": learning.id,
            "title": learning.title,
            "lesson": learning.lesson,
            "trigger_pattern": learning.trigger_pattern,
            "reframe": learning.reframe,
            "jarvis_reminder": learning.jarvis_reminder,
            "recent_evidence": recent_by_learning.get(learning.id, []),
        }
        for learning in learnings
    ]


async def _touch_learning(db: AsyncSession, learning_id: str) -> None:
    result = await db.execute(select(Learning).where(Learning.id == learning_id))
    learning = result.scalar_one_or_none()
    if learning is not None:
        learning.updated_at = datetime.now()
