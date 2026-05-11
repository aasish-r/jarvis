import logging
from datetime import date

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import select

from app.config import settings as app_settings
from app.core.db import get_async_session
from app.domains.settings.models import UserSettings
from app.domains.suggestions.service import approve_suggestion, dismiss_suggestion, get_suggestion
from app.domains.telegram.client import TelegramClient
from app.domains.telegram.inbound import process_message
from app.domains.telegram.linking import complete_linking
from app.domains.telegram.outbound import get_telegram_client
from app.domains.telegram.schemas import TelegramUpdate

logger = logging.getLogger(__name__)

router = APIRouter(tags=["telegram"])


@router.post("/webhook/telegram")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    if (
        not app_settings.telegram_webhook_secret
        or x_telegram_bot_api_secret_token != app_settings.telegram_webhook_secret
    ):
        raise HTTPException(status_code=403, detail="Forbidden")

    body = await request.json()
    update = TelegramUpdate.model_validate(body)

    if update.callback_query:
        await _handle_callback(update)
        return {"ok": True}

    if update.message:
        if not update.message.text:
            client = get_telegram_client()
            if client and update.message.chat:
                await client.send_message(
                    chat_id=str(update.message.chat.id),
                    text="I only understand text for now.",
                )
            return {"ok": True}
        await _handle_message(update)
        return {"ok": True}

    return {"ok": True}


async def _handle_message(update: TelegramUpdate) -> None:
    message = update.message
    chat_id = str(message.chat.id)
    text = message.text

    client = get_telegram_client()
    if client is None:
        return

    if text.startswith("/start "):
        token = text[7:].strip()
        await _handle_start(client, chat_id, token)
        return

    if text.strip() == "/undo":
        await _handle_undo(client, chat_id)
        return

    async with get_async_session() as db:
        result = await db.execute(
            select(UserSettings).where(UserSettings.telegram_chat_id == chat_id)
        )
        settings = result.scalar_one_or_none()

        if settings is None:
            await client.send_message(
                chat_id=chat_id,
                text="Please link your Jarvis account first.",
            )
            return

        if len(text) > 2000:
            from app.domains.journal.service import append_entry

            await append_entry(db, settings.user_id, date.today(), text)
            await client.send_message(chat_id=chat_id, text="Noted ✓")
            return

        result = await process_message(
            db, settings.user_id, text, message_id=message.message_id, chat_id=chat_id
        )

    if result.get("journal_appended"):
        await client.send_message(chat_id=chat_id, text="Noted ✓")
    elif result.get("items"):
        for item in result["items"]:
            await client.send_message(chat_id=chat_id, text=item["confirmation"])
    else:
        await client.send_message(chat_id=chat_id, text="Noted ✓")


async def _handle_start(client: TelegramClient, chat_id: str, token: str) -> None:
    async with get_async_session() as db:
        settings = await complete_linking(db, token, chat_id=chat_id)
        if settings is None:
            await client.send_message(
                chat_id=chat_id,
                text="Link expired or invalid. Please try again from Jarvis Settings.",
            )
            return

    await client.send_message(
        chat_id=chat_id,
        text="✓ Linked to Jarvis! Send me anything to log it.",
    )


async def _handle_undo(client: TelegramClient, chat_id: str) -> None:
    async with get_async_session() as db:
        from app.core.models import InputSource

        result = await db.execute(
            select(UserSettings).where(UserSettings.telegram_chat_id == chat_id)
        )
        settings = result.scalar_one_or_none()
        if settings is None:
            await client.send_message(chat_id=chat_id, text="Account not linked.")
            return

        source_result = await db.execute(
            select(InputSource)
            .where(InputSource.user_id == settings.user_id, InputSource.type == "telegram")
            .order_by(InputSource.created_at.desc())
            .limit(1)
        )
        source = source_result.scalar_one_or_none()

        if source is None:
            await client.send_message(chat_id=chat_id, text="Nothing to undo.")
            return

        from app.domains.suggestions.models import Suggestion

        sugg_result = await db.execute(
            select(Suggestion).where(Suggestion.input_source_id == source.id)
        )
        for sugg in sugg_result.scalars().all():
            await db.delete(sugg)

        await db.delete(source)

    await client.send_message(chat_id=chat_id, text="Undone ✓")


async def _handle_callback(update: TelegramUpdate) -> None:
    callback = update.callback_query
    data = callback.data
    chat_id = str(callback.message.chat.id) if callback.message else None
    message_id = callback.message.message_id if callback.message else None

    client = get_telegram_client()
    if client is None:
        return

    if not data or ":" not in data:
        await client.answer_callback_query(callback.id, text="Invalid action")
        return

    action, suggestion_id = data.split(":", 1)

    async with get_async_session() as db:
        result = await db.execute(
            select(UserSettings).where(UserSettings.telegram_chat_id == chat_id)
        )
        settings = result.scalar_one_or_none()
        if settings is None:
            await client.answer_callback_query(callback.id, text="Account not linked")
            return

        suggestion = await get_suggestion(db, settings.user_id, suggestion_id)
        if suggestion is None:
            await client.answer_callback_query(callback.id, text="No longer available")
            return

        if suggestion.status != "pending":
            await client.answer_callback_query(
                callback.id, text=f"Already {suggestion.status}"
            )
            return

        if action == "approve":
            await approve_suggestion(db, suggestion)
            await client.answer_callback_query(callback.id, text="✓ Approved")
            if chat_id and message_id:
                await client.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=f"✓ <b>Approved</b> — {suggestion.body_text}",
                )
        elif action == "dismiss":
            await dismiss_suggestion(db, suggestion)
            await client.answer_callback_query(callback.id, text="✕ Dismissed")
            if chat_id and message_id:
                await client.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=f"✕ <s>{suggestion.body_text}</s>",
                )
        else:
            await client.answer_callback_query(callback.id, text="Unknown action")
