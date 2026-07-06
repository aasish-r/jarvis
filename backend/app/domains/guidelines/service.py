import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
    payload = _normalize_create_payload(data)
    guideline = Guideline(user_id=user_id, **payload)
    db.add(guideline)
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline created id=%s user=%s", guideline.id, user_id)
    return guideline


# Allowlist of attributes the PATCH route may write. Defensive: a future
# non-column field added to GuidelineUpdate (e.g. a derived input) would
# otherwise raise AttributeError at request time when setattr is called.
# (CR-03)
_UPDATABLE_FIELDS = frozenset({"kind", "params", "is_hard", "dow_mask", "status"})


async def update_guideline(db: AsyncSession, guideline: Guideline, data: dict) -> Guideline:
    # Short-circuit empty PATCH bodies — otherwise the model's
    # `onupdate=func.now()` would bump updated_at on a no-op write,
    # polluting audit history. (WR-04)
    if not data:
        return guideline
    payload = dict(data)
    has_text_only = (
        payload.get("text") is not None
        and payload.get("kind") is None
        and payload.get("params") is None
    )
    if has_text_only:
        text = str(payload.pop("text")).strip()
        payload["kind"] = "generic"
        payload["params"] = {"kind": "generic", "text": text}
    for key, value in payload.items():
        if key not in _UPDATABLE_FIELDS:
            continue
        setattr(guideline, key, value)
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline updated id=%s user=%s", guideline.id, guideline.user_id)
    return guideline


async def archive_guideline(db: AsyncSession, guideline: Guideline) -> Guideline:
    """Soft delete — set status='archived' (D-09). NO hard-delete is exposed."""
    guideline.status = "archived"
    await db.flush()
    await db.refresh(guideline)
    logger.info("Guideline archived id=%s user=%s", guideline.id, guideline.user_id)
    return guideline


def _normalize_create_payload(data: dict) -> dict:
    """Map the text-first create payload onto the stored generic guideline shape."""
    has_text_only = (
        data.get("text") is not None and data.get("kind") is None and data.get("params") is None
    )
    if has_text_only:
        text = str(data["text"]).strip()
        return {
            "kind": "generic",
            "params": {"kind": "generic", "text": text},
            **{k: v for k, v in data.items() if k != "text"},
        }
    has_legacy_and_text = (
        data.get("text") is not None
        and data.get("kind") is not None
        and data.get("params") is not None
    )
    if has_legacy_and_text:
        return {
            **data,
            "params": data["params"]
            if isinstance(data["params"], dict) and "text" in data["params"]
            else {"kind": data["kind"], **data["params"], "text": str(data["text"]).strip()},
        }
    return data
