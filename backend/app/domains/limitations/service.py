import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.limitations.models import Limitation
from app.domains.limitations.similarity import (
    MERGE_THRESHOLD,
    intent_similarity,
    normalize_capability_key,
    normalize_intent,
)

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


async def _increment(db: AsyncSession, limitation: Limitation) -> Limitation:
    limitation.count += 1
    limitation.last_seen_at = _now()
    await db.flush()
    logger.info(
        "Limitation recurrence id=%s user=%s count=%d",
        limitation.id,
        limitation.user_id,
        limitation.count,
    )
    return limitation


async def record_limitation(
    db: AsyncSession,
    user_id: str,
    intent: str,
    capability_key: str | None = None,
) -> Limitation:
    """Record an unmet intent, merging it into a near-duplicate when one exists.

    Auto-merge runs before insert: a matching open Limitation increments its
    counter and last-seen timestamp instead of creating a duplicate row.
    """
    cleaned = intent.strip() or "(unstated intent)"
    normalized = normalize_intent(cleaned)
    key = normalize_capability_key(capability_key)

    candidates = (
        (
            await db.execute(
                select(Limitation).where(
                    Limitation.user_id == user_id,
                    Limitation.status == "open",
                )
            )
        )
        .scalars()
        .all()
    )

    for candidate in candidates:
        same_key = key and candidate.capability_key and key == candidate.capability_key
        similar = (
            normalized
            and candidate.normalized_intent
            and intent_similarity(normalized, candidate.normalized_intent) >= MERGE_THRESHOLD
        )
        if same_key or similar:
            merged = await _increment(db, candidate)
            write_effect(EffectResource.limitations)
            return merged

    limitation = Limitation(
        user_id=user_id,
        intent=cleaned,
        normalized_intent=normalized,
        capability_key=key,
        count=1,
        status="open",
        first_seen_at=_now(),
        last_seen_at=_now(),
    )
    db.add(limitation)
    await db.flush()
    write_effect(EffectResource.limitations)
    logger.info("Limitation recorded id=%s user=%s key=%s", limitation.id, user_id, key)
    return limitation


async def list_limitations(
    db: AsyncSession, user_id: str, status: str = "open"
) -> list[Limitation]:
    """List a user's Limitations grouped by frequency: most-requested first."""
    result = await db.execute(
        select(Limitation)
        .where(Limitation.user_id == user_id, Limitation.status == status)
        .order_by(Limitation.count.desc(), Limitation.last_seen_at.desc())
    )
    return list(result.scalars().all())


async def close_limitation(db: AsyncSession, user_id: str, limitation_id: str) -> Limitation:
    limitation = await db.get(Limitation, limitation_id)
    if limitation is None or limitation.user_id != user_id:
        raise LookupError("Limitation not found")
    limitation.status = "closed"
    limitation.closed_at = _now()
    await db.flush()
    logger.info("Limitation closed id=%s user=%s", limitation.id, user_id)
    write_effect(EffectResource.limitations)
    return limitation
