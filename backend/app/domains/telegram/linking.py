import logging
import secrets
import string
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.settings.models import UserSettings
from app.domains.telegram.models import TelegramLinkToken

logger = logging.getLogger(__name__)

TOKEN_LENGTH = 6
TOKEN_TTL_MINUTES = 10


def _generate_random_token() -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(TOKEN_LENGTH))


async def generate_link_token(db: AsyncSession, user_id: str) -> str:
    await db.execute(delete(TelegramLinkToken).where(TelegramLinkToken.user_id == user_id))

    token = _generate_random_token()
    link_token = TelegramLinkToken(
        user_id=user_id,
        token=token,
        expires_at=datetime.now(UTC) + timedelta(minutes=TOKEN_TTL_MINUTES),
    )
    db.add(link_token)
    await db.flush()
    logger.info("Link token generated user=%s", user_id)
    return token


async def complete_linking(db: AsyncSession, token: str, chat_id: str) -> UserSettings | None:
    result = await db.execute(select(TelegramLinkToken).where(TelegramLinkToken.token == token))
    link_token = result.scalar_one_or_none()

    if link_token is None:
        logger.info("Link token not found token=%s", token)
        return None

    now = datetime.now(UTC)
    expires_at = link_token.expires_at
    # SQLite returns naive datetimes; make comparable with UTC-aware now
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < now:
        logger.info("Link token expired token=%s user=%s", token, link_token.user_id)
        await db.delete(link_token)
        await db.flush()
        return None

    await db.execute(
        update(UserSettings)
        .where(UserSettings.telegram_chat_id == chat_id, UserSettings.user_id != link_token.user_id)
        .values(telegram_chat_id=None)
    )

    settings_result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == link_token.user_id)
    )
    settings = settings_result.scalar_one_or_none()
    if settings is None:
        settings = UserSettings(user_id=link_token.user_id, telegram_chat_id=chat_id)
        db.add(settings)
    else:
        settings.telegram_chat_id = chat_id

    await db.delete(link_token)
    await db.flush()
    logger.info("Account linked user=%s chat_id=%s", link_token.user_id, chat_id)
    return settings
