"""Generic task-action dispatcher.

Routes a `task_action` payload (from Telegram inbound or any future caller) to
the existing tasks service functions, then writes an ai_audit_logs row. Adding
a new action == one new key in ACTION_HANDLERS.
"""

import logging
from datetime import date, time

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.audit.models import AiAuditLog
from app.domains.comments.service import create_comment
from app.domains.tasks.service import (
    complete_task,
    create_task,
    defer_task,
    delete_task,
    get_task,
    schedule_task,
    skip_task,
)

logger = logging.getLogger(__name__)


def _jsonable(value):
    """Coerce common non-JSON-serializable types (date/time) into strings so the
    payload can be stored in the audit log's JSON column."""
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, date | time):
        return value.isoformat()
    return value


async def _load_task(db: AsyncSession, user_id: str, task_id: str):
    task = await get_task(db, user_id, task_id)
    if task is None:
        raise LookupError(f"Task not found: {task_id}")
    return task


async def _handle_complete(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    await complete_task(db, task)
    return {"task_id": task.id, "title": task.title}


async def _handle_skip(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    reason = payload.get("skip_reason")
    await skip_task(db, task, reason=reason)
    return {"task_id": task.id, "title": task.title, "reason": reason}


async def _handle_defer(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    until = payload.get("defer_until")
    if isinstance(until, str):
        until = date.fromisoformat(until)
    await defer_task(db, task, new_date=until, reason=payload.get("defer_reason"))
    return {
        "task_id": task.id,
        "title": task.title,
        "defer_until": until.isoformat() if until else None,
    }


async def _handle_schedule(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    sd = payload.get("schedule_date")
    if sd is None:
        raise ValueError("schedule_date required for schedule action")
    st = payload.get("schedule_time")
    if isinstance(sd, str):
        sd = date.fromisoformat(sd)
    if isinstance(st, str):
        st = time.fromisoformat(st)
    await schedule_task(db, task, scheduled_date=sd, scheduled_time=st)
    return {
        "task_id": task.id,
        "title": task.title,
        "schedule_date": sd.isoformat() if sd else None,
        "schedule_time": st.isoformat() if st else None,
    }


async def _handle_comment(db, user_id, task_id, payload):
    # Validates the task exists / is owned by user before commenting.
    await _load_task(db, user_id, task_id)
    c = await create_comment(
        db,
        user_id,
        task_id,
        body=payload.get("body"),
        source=payload.get("source", "telegram_ai"),
        attachment_ids=payload.get("attachment_ids", []) or [],
        source_message_id=payload.get("source_message_id"),
        ai_confidence=payload.get("ai_confidence"),
    )
    return {"task_id": task_id, "comment_id": getattr(c, "id", None)}


# The domain fields a create action may carry. Anything else (dispatch metadata,
# Telegram-specific keys) is ignored so the payload can be reused across callers.
_CREATE_FIELDS = frozenset(
    {
        "title",
        "description",
        "priority",
        "status",
        "due_date",
        "goal_id",
        "life_area",
        "source_id",
        "ai_reasoning",
        "estimated_minutes",
        "effort_level",
        "effort_category",
        "scheduled_date",
        "scheduled_time",
    }
)


async def _handle_create(db, user_id, task_id, payload):
    data = {key: value for key, value in payload.items() if key in _CREATE_FIELDS}
    if not data.get("title"):
        raise ValueError("title required for create action")
    for key in ("due_date", "scheduled_date"):
        if isinstance(data.get(key), str):
            data[key] = date.fromisoformat(data[key])
    if isinstance(data.get("scheduled_time"), str):
        data["scheduled_time"] = time.fromisoformat(data["scheduled_time"])
    task = await create_task(db, user_id, data)
    return {"task_id": task.id, "title": task.title}


async def _handle_delete(db, user_id, task_id, payload):
    task = await _load_task(db, user_id, task_id)
    title = task.title
    await delete_task(db, task)
    return {"task_id": task_id, "title": title}


ACTION_HANDLERS = {
    "create": _handle_create,
    "complete": _handle_complete,
    "skip": _handle_skip,
    "defer": _handle_defer,
    "schedule": _handle_schedule,
    "comment": _handle_comment,
    "delete": _handle_delete,
}


# Actions that have no target task (the handler creates the row).
_TARGETLESS_ACTIONS = frozenset({"create"})


async def apply_task_action(
    db: AsyncSession,
    user_id: str,
    *,
    action: str,
    target_task_id: str | None = None,
    confidence: float = 1.0,
    auto_applied: bool = True,
    payload: dict | None = None,
    record_audit: bool = True,
) -> dict:
    """Apply a task action. Dispatches to the appropriate handler and, unless
    the caller already audits (``record_audit=False``), writes an
    ai_audit_logs row capturing target/confidence/auto_applied/detail.
    """
    payload = payload or {}
    handler = ACTION_HANDLERS.get(action)
    if handler is None:
        raise ValueError(f"Unknown task action: {action}")
    if action not in _TARGETLESS_ACTIONS and not target_task_id:
        raise ValueError("target_task_id required")

    detail = await handler(db, user_id, target_task_id, payload)

    if record_audit:
        # AiAuditLog has required NOT NULL fields: action_type, input_summary,
        # output_data, model_used. Pack the dispatch metadata into output_data.
        audit = AiAuditLog(
            user_id=user_id,
            action_type=f"task_action:{action}",
            input_summary=f"task_action {action} target={target_task_id}",
            output_data={
                "target_task_id": target_task_id,
                "confidence": confidence,
                "auto_applied": auto_applied,
                "payload": _jsonable(payload),
                "detail": detail,
            },
            model_used="task_action_dispatcher",
        )
        db.add(audit)
        await db.flush()

    logger.info(
        "task_action applied user=%s action=%s task=%s conf=%.2f auto=%s",
        user_id,
        action,
        target_task_id,
        confidence,
        auto_applied,
    )
    return {"action": action, **detail}
