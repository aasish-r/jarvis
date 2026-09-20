"""Pairing-code lifecycle for wellbeing extension linking.

Mirrors ``app/domains/telegram/linking.py``:
  * 6-char alphanumeric one-time code
  * 10-minute TTL
  * one-time-use (consumed_at marked on exchange)

After the first successful exchange for a user we seed
``wellbeing_tracked_domains`` with the default attention-risk allowlist.
"""

from __future__ import annotations

import logging
import secrets
import string
from datetime import UTC, datetime, timedelta

import bcrypt
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.wellbeing.classifier import (
    ANDROID_SEED_PACKAGES,
    SEED_DOMAINS,
    categorize,
    classify,
)
from app.domains.wellbeing.models import (
    WellbeingDevice,
    WellbeingLinkToken,
    WellbeingTrackedDomain,
)

logger = logging.getLogger(__name__)

CODE_LENGTH = 6
CODE_TTL_MINUTES = 10
TOKEN_BYTES = 32


def _generate_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(CODE_LENGTH))


async def generate_link_code(db: AsyncSession, user_id: str) -> WellbeingLinkToken:
    """Issue a fresh pairing code for ``user_id`` (clears any prior unconsumed code)."""
    await db.execute(
        delete(WellbeingLinkToken).where(
            WellbeingLinkToken.user_id == user_id,
            WellbeingLinkToken.consumed_at.is_(None),
        )
    )

    # Retry a few times in the unlikely case of a code collision.
    for _ in range(5):
        code = _generate_code()
        existing = await db.execute(
            select(WellbeingLinkToken).where(WellbeingLinkToken.code == code)
        )
        if existing.scalar_one_or_none() is None:
            break
    else:
        raise RuntimeError("Could not allocate a unique wellbeing pairing code")

    link = WellbeingLinkToken(
        user_id=user_id,
        code=code,
        expires_at=datetime.now(UTC) + timedelta(minutes=CODE_TTL_MINUTES),
    )
    db.add(link)
    await db.flush()
    await db.refresh(link)
    write_effect(EffectResource.wellbeing)
    logger.info("Wellbeing link code generated user=%s", user_id)
    return link


async def _seed_tracked_domains_if_needed(db: AsyncSession, user_id: str) -> None:
    existing = await db.execute(
        select(WellbeingTrackedDomain)
        .where(
            WellbeingTrackedDomain.user_id == user_id,
            WellbeingTrackedDomain.kind == "web",
        )
        .limit(1)
    )
    if existing.scalar_one_or_none() is not None:
        return
    for domain in SEED_DOMAINS:
        db.add(
            WellbeingTrackedDomain(
                user_id=user_id,
                kind="web",
                domain=domain,
                category=categorize(domain),
                enabled=True,
                capture_titles=True,
            )
        )
    await db.flush()
    logger.info("Wellbeing tracked-domains seeded user=%s count=%d", user_id, len(SEED_DOMAINS))


async def _seed_android_packages_if_needed(db: AsyncSession, user_id: str) -> None:
    """Seed default Android tracked packages on first pairing (if none exist yet)."""
    existing = await db.execute(
        select(WellbeingTrackedDomain)
        .where(
            WellbeingTrackedDomain.user_id == user_id,
            WellbeingTrackedDomain.kind == "android",
        )
        .limit(1)
    )
    if existing.scalar_one_or_none() is not None:
        return
    for pkg in ANDROID_SEED_PACKAGES:
        db.add(
            WellbeingTrackedDomain(
                user_id=user_id,
                kind="android",
                app_package=pkg,
                category=classify(app_package=pkg),
                enabled=True,
                capture_titles=False,
            )
        )
    await db.flush()
    logger.info(
        "Wellbeing android packages seeded user=%s count=%d", user_id, len(ANDROID_SEED_PACKAGES)
    )


async def exchange_code(
    db: AsyncSession, code: str, device_name: str
) -> tuple[WellbeingDevice, str] | None:
    """Exchange a pairing code for a fresh device + raw bearer token.

    Returns ``None`` if the code is invalid, expired, or already consumed.
    The raw token (``f"{device_id}.{secret}"``) is shown to the caller ONCE
    and never stored; only the bcrypt hash of ``secret`` is persisted.
    """
    result = await db.execute(select(WellbeingLinkToken).where(WellbeingLinkToken.code == code))
    link = result.scalar_one_or_none()
    if link is None:
        logger.info("Wellbeing exchange failed: code not found")
        return None

    if link.consumed_at is not None:
        logger.info("Wellbeing exchange failed: code already consumed user=%s", link.user_id)
        return None

    now = datetime.now(UTC)
    expires_at = link.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < now:
        logger.info("Wellbeing exchange failed: code expired user=%s", link.user_id)
        return None

    secret = secrets.token_urlsafe(TOKEN_BYTES)
    token_hash = bcrypt.hashpw(secret.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    device = WellbeingDevice(
        user_id=link.user_id,
        name=device_name,
        token_hash=token_hash,
    )
    db.add(device)
    await db.flush()
    await db.refresh(device)

    link.consumed_at = now
    await db.flush()

    await _seed_tracked_domains_if_needed(db, link.user_id)
    await _seed_android_packages_if_needed(db, link.user_id)

    write_effect(EffectResource.wellbeing)
    raw_token = f"{device.id}.{secret}"
    logger.info("Wellbeing device linked user=%s device_id=%s", link.user_id, device.id)
    return device, raw_token
