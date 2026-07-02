from collections import Counter
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.learnings.models import Learning, LearningEvidence

POLARITIES = ("followed", "drifted", "noticed")
_UPDATABLE_LEARNING_FIELDS = frozenset(
    {"title", "lesson", "trigger_pattern", "reframe", "jarvis_reminder", "tags", "status"}
)
_UPDATABLE_EVIDENCE_FIELDS = frozenset({"occurred_on", "polarity", "summary", "quote"})


def _empty_counts() -> dict[str, int]:
    return {p: 0 for p in POLARITIES}


async def list_learnings(
    db: AsyncSession, user_id: str, status: str | None = "active"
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


async def create_learning(db: AsyncSession, user_id: str, data: dict) -> Learning:
    learning = Learning(user_id=user_id, **data)
    db.add(learning)
    await db.flush()
    await db.refresh(learning)
    return learning


async def update_learning(db: AsyncSession, learning: Learning, data: dict) -> Learning:
    if not data:
        return learning
    for key, value in data.items():
        if key not in _UPDATABLE_LEARNING_FIELDS:
            continue
        setattr(learning, key, value)
    await db.flush()
    await db.refresh(learning)
    return learning


async def archive_learning(db: AsyncSession, learning: Learning) -> Learning:
    learning.status = "archived"
    await db.flush()
    await db.refresh(learning)
    return learning


async def create_evidence(
    db: AsyncSession, user_id: str, learning_id: str, data: dict
) -> LearningEvidence:
    evidence = LearningEvidence(user_id=user_id, learning_id=learning_id, **data)
    db.add(evidence)
    await db.flush()
    await db.refresh(evidence)
    return evidence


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
    await db.flush()
    await db.refresh(evidence)
    return evidence


async def delete_evidence(db: AsyncSession, evidence: LearningEvidence) -> None:
    await db.delete(evidence)
    await db.flush()


async def active_learnings_context(db: AsyncSession, user_id: str, limit: int = 8) -> list[dict]:
    result = await db.execute(
        select(Learning)
        .where(Learning.user_id == user_id, Learning.status == "active")
        .order_by(Learning.updated_at.desc())
        .limit(limit)
    )
    learnings = list(result.scalars().all())
    if not learnings:
        return []

    evidence_result = await db.execute(
        select(LearningEvidence)
        .where(
            LearningEvidence.user_id == user_id,
            LearningEvidence.learning_id.in_([learning.id for learning in learnings]),
        )
        .order_by(LearningEvidence.occurred_on.desc(), LearningEvidence.created_at.desc())
    )
    evidence_by_learning: dict[str, list[LearningEvidence]] = {}
    for evidence in evidence_result.scalars().all():
        evidence_by_learning.setdefault(evidence.learning_id, [])
        if len(evidence_by_learning[evidence.learning_id]) < 3:
            evidence_by_learning[evidence.learning_id].append(evidence)

    return [
        {
            "id": learning.id,
            "title": learning.title,
            "lesson": learning.lesson,
            "trigger_pattern": learning.trigger_pattern,
            "reframe": learning.reframe,
            "jarvis_reminder": learning.jarvis_reminder,
            "recent_evidence": [
                {
                    "polarity": evidence.polarity,
                    "summary": evidence.summary,
                    "occurred_on": evidence.occurred_on.isoformat(),
                }
                for evidence in evidence_by_learning.get(learning.id, [])
            ],
        }
        for learning in learnings
    ]


async def materialize_learning_suggestion(
    db: AsyncSession, user_id: str, parsed: dict
) -> Learning:
    return await create_learning(
        db,
        user_id,
        {
            "title": parsed["title"],
            "lesson": parsed["lesson"],
            "trigger_pattern": parsed.get("trigger_pattern"),
            "reframe": parsed.get("reframe"),
            "jarvis_reminder": parsed.get("jarvis_reminder"),
            "tags": parsed.get("tags") or [],
        },
    )


async def materialize_learning_evidence_suggestion(
    db: AsyncSession,
    user_id: str,
    parsed: dict,
    *,
    input_source_id: str | None,
    fallback_date: date,
) -> LearningEvidence:
    learning = await get_learning(db, user_id, parsed["learning_id"])
    if learning is None or learning.status != "active":
        raise ValueError("Learning not found")
    return await create_evidence(
        db,
        user_id,
        learning.id,
        {
            "input_source_id": input_source_id,
            "occurred_on": date.fromisoformat(parsed.get("occurred_on") or fallback_date.isoformat()),
            "polarity": parsed["polarity"],
            "summary": parsed["summary"],
            "quote": parsed.get("quote"),
        },
    )
