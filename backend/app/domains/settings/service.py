import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.settings.consent import (
    ConsentFamily,
    allows_read,
    normalize_coach_sources,
)
from app.domains.settings.methods import normalize_coach_methods
from app.domains.settings.models import UserSettings
from app.domains.settings.push import Initiation, allows_initiation
from app.domains.settings.surfaces import normalize_surfaces

logger = logging.getLogger(__name__)


async def get_or_create(db: AsyncSession, user_id: str) -> UserSettings:
    result = await db.execute(select(UserSettings).where(UserSettings.user_id == user_id))
    settings = result.scalar_one_or_none()
    if settings is None:
        settings = UserSettings(user_id=user_id)
        db.add(settings)
        await db.flush()
        logger.info("UserSettings created user=%s", user_id)
    return settings


async def get_push_level(db: AsyncSession, user_id: str) -> int:
    """The user's global push level (1–5), creating the defaults row if needed."""
    return (await get_or_create(db, user_id)).push_level


async def may_initiate(db: AsyncSession, user_id: str, initiation: Initiation) -> bool:
    """Whether the user's push level permits this class of unprompted coach contact.

    The one gate every proactive producer calls (#170). It reads the live global
    setting, so changing the setting changes subsequent behaviour.
    """
    return allows_initiation(await get_push_level(db, user_id), initiation)


async def get_coach_sources(db: AsyncSession, user_id: str) -> dict[str, bool]:
    """The user's normalized consent map (missing/unknown keys resolved to defaults)."""
    return normalize_coach_sources((await get_or_create(db, user_id)).coach_sources)


async def get_coach_methods(db: AsyncSession, user_id: str) -> dict[str, bool]:
    """The user's normalized optional-method map (all five on unless switched off)."""
    return normalize_coach_methods((await get_or_create(db, user_id)).coach_methods)


async def may_read(db: AsyncSession, user_id: str, family: ConsentFamily) -> bool:
    """Whether the user has consented to the coach reading this family.

    The one enforcement helper every coach-context read must call (#171).
    Switching a family off stops new reads and signals; stored data is kept.
    """
    return allows_read((await get_or_create(db, user_id)).coach_sources, family)


async def get_memory_enabled(db: AsyncSession, user_id: str) -> bool:
    """Whether the Assistant may save new memories (#290 T2, default on).

    Read-only: a user with no settings row has memory on. Turning the switch off
    stops new saves only — stored facts stay visible and are still injected into
    the Assistant's context.
    """
    value = (
        await db.execute(select(UserSettings.memory_enabled).where(UserSettings.user_id == user_id))
    ).scalar_one_or_none()
    return True if value is None else bool(value)


async def update_settings(db: AsyncSession, settings: UserSettings, data: dict) -> UserSettings:
    coach_sources = data.get("coach_sources")
    coach_methods = data.get("coach_methods")
    surfaces = data.get("surfaces")
    for key, value in data.items():
        if key in ("coach_sources", "coach_methods", "surfaces"):
            continue
        setattr(settings, key, value)
    if coach_sources is not None:
        merged = normalize_coach_sources(settings.coach_sources)
        merged.update({key: value for key, value in coach_sources.items() if value is not None})
        settings.coach_sources = merged
    if coach_methods is not None:
        merged_methods = normalize_coach_methods(settings.coach_methods)
        merged_methods.update(
            {key: value for key, value in coach_methods.items() if value is not None}
        )
        settings.coach_methods = merged_methods
    if surfaces is not None:
        settings.surfaces = normalize_surfaces(
            {**normalize_surfaces(settings.surfaces), **surfaces}
        )
    await db.flush()
    write_effect(EffectResource.settings)
    logger.info("UserSettings updated user=%s", settings.user_id)
    await db.refresh(settings)
    return settings


async def get_health_page_state(db: AsyncSession, user_id: str) -> dict:
    """The viewer's Health page arrangement and tip history (#555), never ``None``."""
    settings = await get_or_create(db, user_id)
    return dict(settings.health_page or {})


async def set_health_card_placement(
    db: AsyncSession,
    user_id: str,
    owner_id: str,
    key: str,
    *,
    pinned: bool | None,
    hidden: bool | None,
) -> dict:
    """Pin or hide one card on ``owner_id``'s record for this viewer (#555).

    Pinning and hiding are independent switches; the newest pin goes first.
    """
    settings = await get_or_create(db, user_id)
    state = dict(settings.health_page or {})
    profiles = dict(state.get("profiles", {}))
    placement = {k: list(v) for k, v in profiles.get(owner_id, {}).items()}
    for name, value in (("pinned", pinned), ("hidden", hidden)):
        if value is None:
            continue
        keys = [k for k in placement.get(name, []) if k != key]
        placement[name] = [key, *keys] if value else keys
    profiles[owner_id] = placement
    state["profiles"] = profiles
    settings.health_page = state
    await db.flush()
    write_effect(EffectResource.settings)
    return state


async def record_health_tip_shown(db: AsyncSession, user_id: str, tip_key: str, day: str) -> None:
    """Remember the day a Health tip was last offered (#555 T5 reads it)."""
    settings = await get_or_create(db, user_id)
    state = dict(settings.health_page or {})
    tips = dict(state.get("tips", {}))
    tips[tip_key] = day
    state["tips"] = tips
    settings.health_page = state
    await db.flush()


async def get_money_occasion_dismissed(db: AsyncSession, user_id: str) -> set[str]:
    """ISO days whose Money "one occasion?" card the owner dismissed (#574)."""
    settings = await get_or_create(db, user_id)
    return set(settings.money_occasion_dismissed or [])


async def set_money_occasion_dismissed(
    db: AsyncSession, user_id: str, day: str, dismissed: bool
) -> None:
    """Hide (or bring back, for Undo) one day's Money occasion card."""
    settings = await get_or_create(db, user_id)
    days = [d for d in (settings.money_occasion_dismissed or []) if d != day]
    if dismissed:
        days.append(day)
    settings.money_occasion_dismissed = sorted(days)[-200:]
    await db.flush()
    write_effect(EffectResource.finance)
