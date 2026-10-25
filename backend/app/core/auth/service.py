import asyncio
import logging
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.email import email_delivery_configured
from app.core.models import User

logger = logging.getLogger(__name__)

# JWT claim value that scopes a token to the forced password-change flow. Login
# with a temporary password issues one; every auth dependency except the
# change-password routes rejects it.
PASSWORD_CHANGE_SCOPE = "password_change"

# Unambiguous alphabet: no 0/O, 1/l/I, or look-alike pairs. 16 characters from
# 54 symbols is ~92 bits. It stays valid until the user changes it; a new reset
# only replaces it after the per-account cooldown.
TEMP_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"
TEMP_PASSWORD_LENGTH = 16


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def generate_temp_password() -> str:
    return "".join(secrets.choice(TEMP_PASSWORD_ALPHABET) for _ in range(TEMP_PASSWORD_LENGTH))


def create_token(user_id: str, scope: str | None = None, expiry_minutes: int | None = None) -> str:
    """Issue a JWT. ``scope`` narrows it; ``expiry_minutes`` overrides the default."""
    now = datetime.now(UTC)
    if expiry_minutes is None:
        expiry_minutes = settings.jwt_expiry_days * 24 * 60
    payload: dict = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": now + timedelta(minutes=expiry_minutes),
    }
    if scope is not None:
        payload["scope"] = scope
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        user_id = payload.get("sub")
        if not user_id:
            return None
        return {
            "sub": user_id,
            "iat": payload.get("iat"),
            "scope": payload.get("scope"),
        }
    except jwt.PyJWTError:
        return None


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: str) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


def as_utc(value: datetime) -> datetime:
    """Normalize a stored datetime to UTC.

    SQLite drops tzinfo on round-trip; this app writes UTC, so a naive read is
    UTC wall time, not local time. Same convention as the domain services.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _password_reset_cooldown_active(user: User) -> bool:
    requested_at = user.password_reset_requested_at
    if requested_at is None:
        return False
    elapsed = datetime.now(UTC) - as_utc(requested_at)
    return elapsed < timedelta(seconds=settings.password_reset_cooldown_seconds)


async def _hash_in_thread(password: str) -> str:
    """Run bcrypt off the event loop (it is deliberately slow CPU work)."""
    return await asyncio.to_thread(hash_password, password)


async def _equalize_reset_timing() -> None:
    """Spend one bcrypt generation on a request that will not reset a password.

    A hit hashes the temporary password, so a miss (unknown address, cooldown,
    or no delivery path) must do the same work; otherwise response latency
    reveals whether an address is registered.
    """
    await _hash_in_thread(secrets.token_urlsafe(24))


async def set_temporary_password(db: AsyncSession, user: User, temp_password: str) -> None:
    """Replace the password with ``temp_password`` and force a change on next use.

    ``password_changed_at`` is bumped here too, which retires every JWT issued
    before the reset.
    """
    now = datetime.now(UTC)
    user.password_hash = await _hash_in_thread(temp_password)
    user.must_change_password = True
    user.password_changed_at = now
    user.password_reset_requested_at = now
    await db.flush()


async def request_password_reset(db: AsyncSession, email: str) -> tuple[User, str] | None:
    """Issue a temporary password for ``email``, or ``None`` when nothing is sent.

    ``None`` covers an unknown address, the per-account cooldown, and a
    deployment with no email delivery configured, so the HTTP layer can keep the
    response identical for all three.

    With no delivery path the user record is left alone on purpose: replacing the
    password and then failing to send the temporary one would lock the account
    out with no way back in.
    """
    user = await get_user_by_email(db, email)
    if user is None:
        await _equalize_reset_timing()
        return None
    if not email_delivery_configured():
        await _equalize_reset_timing()
        logger.warning(
            "Password reset not issued: no SMTP host or email outbox configured user=%s",
            user.id,
        )
        return None
    if _password_reset_cooldown_active(user):
        await _equalize_reset_timing()
        return None
    temp_password = generate_temp_password()
    await set_temporary_password(db, user, temp_password)
    return user, temp_password


async def change_user_password(db: AsyncSession, user: User, new_password: str) -> None:
    user.password_hash = await _hash_in_thread(new_password)
    user.password_changed_at = datetime.now(UTC)
    user.must_change_password = False
    await db.flush()


async def create_user(db: AsyncSession, email: str, password: str, name: str) -> User:
    user = User(
        email=email,
        password_hash=hash_password(password),
        name=name,
    )
    db.add(user)
    await db.flush()
    return user
