"""Reply-to-task fast path.

Resolves which actions to dispatch when the user replies to a bot-sent task message.
Photos always become a comment; text is keyword-classified first, falling back to a
small LLM classifier call.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tasks.actions import apply_task_action
from app.domains.tasks.models import Task
from app.domains.telegram.reply_classifier import classify_keyword

logger = logging.getLogger(__name__)


async def handle_reply(
    db: AsyncSession,
    *,
    user_id: str,
    task: Task,
    text: str,
    photo_attachment_ids: list[str],
    source_message_id: str,
    llm,
) -> list[dict]:
    actions: list[dict] = []
    text_clean = (text or "").strip()

    async def _comment_reply(body: str) -> list[dict]:
        result = await apply_task_action(
            db,
            user_id,
            action="comment",
            target_task_id=task.id,
            confidence=1.0,
            auto_applied=True,
            payload={
                "body": body,
                "source": "telegram_reply",
                "attachment_ids": [],
                "source_message_id": source_message_id,
            },
        )
        return [result]

    # 1. Photos → always a comment with caption (or no body if no caption)
    if photo_attachment_ids:
        result = await apply_task_action(
            db,
            user_id,
            action="comment",
            target_task_id=task.id,
            confidence=1.0,
            auto_applied=True,
            payload={
                "body": text_clean or None,
                "source": "telegram_reply",
                "attachment_ids": photo_attachment_ids,
                "source_message_id": source_message_id,
            },
        )
        actions.append(result)
        # Photo + caption: do NOT also keyword-classify the caption — the photo
        # signals "this is evidence", not an instruction. Captions like "done"
        # would otherwise mark complete and lose the receipt context.
        return actions

    # 2. Pure text reply: keyword fast-path
    kw = classify_keyword(text_clean) if text_clean else None
    if kw is not None:
        result = await apply_task_action(
            db,
            user_id,
            action=kw["action"],
            target_task_id=task.id,
            confidence=1.0,
            auto_applied=True,
            payload={k: v for k, v in kw.items() if k != "action"},
        )
        actions.append(result)
        return actions

    # 3. Fallback: classify-only LLM
    if not text_clean or llm is None:
        # Empty reply or no LLM available → treat as a comment
        return await _comment_reply(text_clean or "(empty reply)")

    from app.ai.reply_classifier_llm import classify_reply_with_llm

    try:
        classified = await classify_reply_with_llm(
            llm,
            task_title=task.title,
            task_status=task.status,
            text=text_clean,
        )
    except Exception:
        logger.warning(
            "Reply classifier failed user=%s task=%s — falling back to comment",
            user_id,
            task.id,
            exc_info=True,
        )
        return await _comment_reply(text_clean)

    for a in classified:
        payload = a.model_dump(exclude={"action"}, exclude_none=True)
        if a.action == "comment":
            payload.setdefault("body", text_clean)
            payload["source"] = "telegram_reply"
            payload["source_message_id"] = source_message_id
            payload["attachment_ids"] = []
        result = await apply_task_action(
            db,
            user_id,
            action=a.action,
            target_task_id=task.id,
            confidence=1.0,
            auto_applied=True,
            payload=payload,
        )
        actions.append(result)
    return actions
