from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.telegram import pending_actions
from app.domains.telegram.pending_actions import PENDING_ACTION_TTL_SECONDS


async def stage_pending_action(
    db: AsyncSession,
    *,
    user_id: str,
    suggestion,
    chat_id: str,
    telegram_message_id: int,
    candidate_titles: dict[str, str],
    staged_attachment_ids: list[str],
) -> dict:
    """Insert a PendingTelegramAction row and build an inline keyboard payload."""

    payload = dict(suggestion.parsed_data or {})
    payload["body_text"] = suggestion.body_text
    pending = await pending_actions.create(
        db,
        user_id=user_id,
        payload=payload,
        staged_attachment_ids=staged_attachment_ids,
        chat_id=chat_id,
        telegram_message_id=telegram_message_id,
        ttl_seconds=PENDING_ACTION_TTL_SECONDS,
    )

    rows = []
    for cid in (payload.get("candidate_task_ids") or [])[:3]:
        title = (candidate_titles.get(cid) or cid)[:40]
        rows.append([{"text": title, "callback_data": f"act:{pending.id}:{cid}"}])
    rows.append([{"text": "Cancel", "callback_data": f"actcancel:{pending.id}"}])

    return {
        "pending_id": pending.id,
        "reply_markup": {"inline_keyboard": rows},
        "prompt": (f"Which task does this go on? — {(payload.get('action') or 'action').title()}"),
    }
