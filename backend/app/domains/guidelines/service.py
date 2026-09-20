import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.guidelines.models import Guideline

logger = logging.getLogger(__name__)


async def list_guidelines(
    db: AsyncSession, user_id: str, status: str | None = None
) -> list[Guideline]:
    """Locked consumer-contract signature for Phase 9/10/11 reads (D-16)."""
    stmt = select(Guideline).where(Guideline.user_id == user_id)
    if status is not None:
        stmt = stmt.where(Guideline.status == status)
    result = await db.execute(stmt)
    items = list(result.scalars().all())
    logger.debug("Listed guidelines user=%s status=%s count=%d", user_id, status, len(items))
    return items


async def get_guideline(db: AsyncSession, user_id: str, guideline_id: str) -> Guideline | None:
    result = await db.execute(
        select(Guideline).where(Guideline.id == guideline_id, Guideline.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_guideline(db: AsyncSession, user_id: str, data: dict) -> Guideline:
    guideline = Guideline(
        user_id=user_id,
        kind="generic",
        params={"kind": "generic", "text": str(data["text"]).strip()},
        is_hard=bool(data.get("is_hard", False)),
        dow_mask=str(data.get("dow_mask", "MTWTFSS")),
    )
    db.add(guideline)
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline created id=%s user=%s", guideline.id, user_id)
    write_effect(EffectResource.guidelines)
    return guideline


_UPDATABLE_FIELDS = frozenset({"is_hard", "dow_mask", "status"})


async def update_guideline(db: AsyncSession, guideline: Guideline, data: dict) -> Guideline:
    if not data:
        return guideline
    if "text" in data:
        guideline.params = {"kind": "generic", "text": str(data["text"]).strip()}
    for key, value in data.items():
        if key not in _UPDATABLE_FIELDS:
            continue
        setattr(guideline, key, value)
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline updated id=%s user=%s", guideline.id, guideline.user_id)
    write_effect(EffectResource.guidelines)
    return guideline


async def archive_guideline(db: AsyncSession, guideline: Guideline) -> Guideline:
    """Soft delete — set status='archived' (D-09). NO hard-delete is exposed."""
    guideline.status = "archived"
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline archived id=%s user=%s", guideline.id, guideline.user_id)
    write_effect(EffectResource.guidelines)
    return guideline
