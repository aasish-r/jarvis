import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.core.models import InputSource
from app.domains.settings.models import UserSettings
from app.domains.suggestions.models import Suggestion
from app.domains.telegram.client import TelegramClient

logger = logging.getLogger(__name__)

_client: TelegramClient | None = None


def get_telegram_client() -> TelegramClient | None:
    global _client
    if not app_settings.telegram_bot_token:
        return None
    if _client is None:
        _client = TelegramClient(token=app_settings.telegram_bot_token)
    return _client


def format_suggestion_message(suggestion: Suggestion) -> tuple[str, dict]:
    lines = [f"\U0001f514 <b>New suggestion — {suggestion.type}</b>\n"]
    lines.append(suggestion.body_text)
    lines.append("")

    parsed = suggestion.parsed_data or {}
    for key, value in parsed.items():
        if value is not None and value != "" and value != [] and key != "ai_reasoning":
            label = key.replace("_", " ").title()
            lines.append(f"<b>{label}</b>  {value}")

    text = "\n".join(lines)
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "✓ Approve", "callback_data": f"approve:{suggestion.id}"},
                {"text": "✕ Dismiss", "callback_data": f"dismiss:{suggestion.id}"},
            ]
        ]
    }
    return text, keyboard


async def notify_new_suggestion(db: AsyncSession, suggestion: Suggestion) -> None:
    client = get_telegram_client()
    if client is None:
        return

    result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == suggestion.user_id)
    )
    settings = result.scalar_one_or_none()
    if settings is None or not settings.telegram_chat_id:
        return

    # Skip if suggestion originated from telegram
    if suggestion.input_source_id:
        source_result = await db.execute(
            select(InputSource).where(InputSource.id == suggestion.input_source_id)
        )
        source = source_result.scalar_one_or_none()
        if source and source.type == "telegram":
            logger.debug(
                "Skipping telegram push for telegram-sourced suggestion id=%s", suggestion.id
            )
            return

    text, keyboard = format_suggestion_message(suggestion)

    try:
        await client.send_message(
            chat_id=settings.telegram_chat_id,
            text=text,
            reply_markup=keyboard,
        )
        logger.info("Telegram push sent suggestion=%s user=%s", suggestion.id, suggestion.user_id)
    except Exception:
        logger.warning(
            "Telegram push failed suggestion=%s user=%s",
            suggestion.id,
            suggestion.user_id,
            exc_info=True,
        )


async def notify_notification(db: AsyncSession, user_id: str, title: str, body: str) -> bool:
    client = get_telegram_client()
    if client is None:
        return False
    settings = await db.scalar(select(UserSettings).where(UserSettings.user_id == user_id))
    if settings is None or not settings.telegram_chat_id:
        return False
    try:
        await client.send_message(chat_id=settings.telegram_chat_id, text=f"{title}\n\n{body}")
        return True
    except Exception:
        logger.warning("Telegram notification failed user=%s", user_id, exc_info=True)
        return False
