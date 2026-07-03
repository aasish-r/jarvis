import logging

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import select

from app.ai.llm import LiteLLMClient
from app.config import settings as app_settings
from app.core.db import get_async_session
from app.core.models import InputSource
from app.domains.journal.service import append_entry
from app.domains.settings.models import UserSettings
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.service import approve_suggestion, dismiss_suggestion, get_suggestion
from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.service import get_task
from app.domains.telegram import outbound_messages, pending_actions
from app.domains.telegram.action_messages import format_action_confirmation
from app.domains.telegram.client import TelegramClient
from app.domains.telegram.inbound import process_message, resolve_message_date
from app.domains.telegram.inbound_reply import handle_reply
from app.domains.telegram.linking import complete_linking
from app.domains.telegram.outbound import get_telegram_client
from app.domains.telegram.photo_ingest import ingest_photos
from app.domains.telegram.schemas import TelegramUpdate

logger = logging.getLogger(__name__)

router = APIRouter(tags=["telegram"])


def _get_llm() -> LiteLLMClient | None:
    """Construct a LiteLLM client for reply classification, if configured."""
    if not app_settings.llm_api_key:
        return None
    return LiteLLMClient(
        model=app_settings.simple_model,
        api_key=app_settings.llm_api_key,
    )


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
        # Photo+caption replies need to flow through _handle_message; we no
        # longer reject text-less messages here. _handle_message decides what
        # to do when both text/caption and photo are missing.
        await _handle_message(update)
        return {"ok": True}

    return {"ok": True}


async def _handle_message(update: TelegramUpdate) -> None:
    message = update.message
    chat_id = str(message.chat.id)
    text = message.text or message.caption or ""
    photo_file_ids: list[str] = []
    if message.photo:
        photo_file_ids = [message.photo[-1].file_id]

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

        # --- Reply-to-task fast path ---
        if message.reply_to_message:
            ob = await outbound_messages.lookup(
                db,
                chat_id=chat_id,
                message_id=message.reply_to_message.message_id,
            )
            if ob is not None and ob.user_id == settings.user_id:
                task = await get_task(db, settings.user_id, ob.task_id)
                if task is None:
                    await client.send_message(chat_id=chat_id, text="That task was deleted.")
                    return

                attachment_ids: list[str] = []
                if photo_file_ids:
                    attachment_ids = await ingest_photos(
                        db,
                        settings.user_id,
                        telegram_file_ids=photo_file_ids,
                        client=client,
                    )

                llm = _get_llm()

                actions = await handle_reply(
                    db,
                    user_id=settings.user_id,
                    task=task,
                    text=text,
                    photo_attachment_ids=attachment_ids,
                    source_message_id=str(message.message_id),
                    llm=llm,
                )
                # Hydrate title for formatting
                await db.refresh(task)
                for act in actions:
                    act.setdefault("title", task.title)
                    # Intentional: do NOT record this confirmation as a task outbound.
                    # Otherwise replying to a confirmation would trigger another action
                    # against the same task instead of falling through to the free-form
                    # pipeline.
                    await client.send_message(chat_id=chat_id, text=format_action_confirmation(act))
                return

        # --- Free-form path (existing logic) ---
        if not text:
            await client.send_message(
                chat_id=chat_id,
                text="I only understand text or photo+caption for now.",
            )
            return

        if len(text) > 2000:
            entry_date = await resolve_message_date(db, settings.user_id, message.date)
            await append_entry(db, settings.user_id, entry_date, text)
            await client.send_message(chat_id=chat_id, text="Noted ✓")
            return

        result = await process_message(
            db,
            settings.user_id,
            text,
            message_id=message.message_id,
            chat_id=chat_id,
            message_timestamp=message.date,
        )

    if result.get("duplicate"):
        # A previous webhook delivery for this telegram_message_id already
        # ran. Don't double-notify the user; the original confirmation/nudge
        # was sent on the first attempt.
        return
    if result.get("error"):
        # Extraction crashed (typically LLM timeout). The text is preserved in
        # the day's journal entry as a fail-safe, but we must not let the user
        # think their structured log (meal, task, weight) was captured.
        await client.send_message(
            chat_id=chat_id,
            text=(
                "⚠️ Saved your message to your journal, but I couldn't auto-process it "
                "(model timed out). Resend it in a moment if it was a meal or task."
            ),
        )
    elif result.get("journal_appended"):
        await client.send_message(chat_id=chat_id, text="Noted ✓")
    elif result.get("items") or result.get("pending_actions") or result.get("pending_suggestions"):
        for item in result.get("items", []):
            sent = await client.send_message(chat_id=chat_id, text=item["confirmation"])
            if (
                item.get("type") == "task"
                and item.get("record_id")
                and sent
                and sent.get("message_id")
            ):
                async with get_async_session() as db2:
                    await outbound_messages.record(
                        db2,
                        user_id=settings.user_id,
                        chat_id=chat_id,
                        message_id=sent["message_id"],
                        task_id=item["record_id"],
                    )
        for pending in result.get("pending_actions", []):
            await client.send_message(
                chat_id=chat_id,
                text=pending["prompt"],
                reply_markup=pending["reply_markup"],
            )
        for pending_sugg in result.get("pending_suggestions", []) or []:
            nudge = pending_sugg.get("nudge_text")
            if nudge:
                await client.send_message(chat_id=chat_id, text=nudge)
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

    # Disambiguation: pick a candidate task for a pending task_action.
    if data.startswith("act:"):
        try:
            _, pending_id, task_id = data.split(":", 2)
        except ValueError:
            await client.answer_callback_query(callback.id, text="Invalid action")
            return
        async with get_async_session() as db:
            # Pre-flight authorization: verify the click came from the chat
            # that staged the pending action BEFORE we consume the row.
            # Otherwise a malicious chat could repeatedly burn pending rows
            # belonging to other users.
            preflight = await pending_actions.get_active(db, pending_id)
            if preflight is None:
                await client.answer_callback_query(callback.id, text="Expired")
                return
            if chat_id != preflight.chat_id:
                logger.warning(
                    "Telegram act: callback chat_id mismatch pending_id=%s "
                    "callback_chat=%s pending_chat=%s",
                    pending_id,
                    chat_id,
                    preflight.chat_id,
                )
                await client.answer_callback_query(callback.id, text="Cannot apply")
                return
            # Atomically consume: only one concurrent caller can win the row.
            pending = await pending_actions.consume(db, pending_id=pending_id)
            if pending is None:
                # Lost the race to another concurrent delivery.
                await client.answer_callback_query(callback.id, text="Expired")
                return
            payload = dict(pending.payload or {})
            action_name = payload.get("action")
            attach_ids = pending.staged_attachment_ids or []
            try:
                detail = await apply_task_action(
                    db,
                    pending.user_id,
                    action=action_name,
                    target_task_id=task_id,
                    confidence=payload.get("target_confidence") or 0.0,
                    auto_applied=False,
                    payload={
                        **payload,
                        "source": "telegram_ai",
                        "attachment_ids": attach_ids,
                    },
                )
            except Exception:
                logger.exception(
                    "apply_task_action failed after consume pending_id=%s user=%s",
                    pending_id,
                    pending.user_id,
                )
                await client.send_message(
                    chat_id=str(callback.message.chat.id),
                    text="Couldn't apply that action — please try again.",
                )
                await client.answer_callback_query(callback.id)
                return
            task = await get_task(db, pending.user_id, task_id)
            detail.setdefault("title", task.title if task else "task")
            await client.send_message(
                chat_id=str(callback.message.chat.id),
                text=format_action_confirmation(detail),
            )
        await client.answer_callback_query(callback.id)
        return

    if data.startswith("actcancel:"):
        try:
            _, pending_id = data.split(":", 1)
        except ValueError:
            await client.answer_callback_query(callback.id, text="Invalid action")
            return
        async with get_async_session() as db:
            preflight = await pending_actions.get(db, pending_id)
            if preflight is not None and chat_id != preflight.chat_id:
                logger.warning(
                    "Telegram actcancel: callback chat_id mismatch pending_id=%s "
                    "callback_chat=%s pending_chat=%s",
                    pending_id,
                    chat_id,
                    preflight.chat_id,
                )
                await client.answer_callback_query(callback.id, text="Cannot apply")
                return
            # Atomically consume so cancellation only happens once.
            pending = await pending_actions.consume(db, pending_id=pending_id)
            if pending is not None:
                # Best-effort: delete any staged GCS attachments
                from sqlalchemy import select as _select

                from app.domains.comments import storage
                from app.domains.comments.models import CommentAttachment

                if pending.staged_attachment_ids:
                    rows = (
                        (
                            await db.execute(
                                _select(CommentAttachment).where(
                                    CommentAttachment.id.in_(pending.staged_attachment_ids)
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    for a in rows:
                        try:
                            storage.delete_object(a.gcs_object)
                        except Exception:
                            logger.warning(
                                "Failed to delete staged GCS object %s",
                                a.gcs_object,
                                exc_info=True,
                            )
                        await db.delete(a)
        await client.answer_callback_query(callback.id, text="Cancelled")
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
            await client.answer_callback_query(callback.id, text=f"Already {suggestion.status}")
            return

        if action == "approve":
            try:
                await approve_suggestion(db, suggestion)
            except (ValidationError, ValueError) as exc:
                logger.warning(
                    "Failed to approve suggestion id=%s user=%s: %s",
                    suggestion.id,
                    settings.user_id,
                    exc,
                )
                await client.answer_callback_query(callback.id, text="Invalid suggestion")
                return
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
