import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from datetime import date

import anyio
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy import Date, column, or_, select, table
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import trust
from app.ai.assistant import (
    AssistantEvent,
    confirmation_view,
    get_assistant_llm,
    stream_turn,
)
from app.ai.capabilities import get_capability_registry, get_view_component_spec
from app.ai.capabilities.finance import (
    FINANCE_RENEWAL_COMPONENT_ID,
    FINANCE_REVIEW_COMPONENT_ID,
    finance_renewal_view,
    finance_review_view,
    money_review_copy,
    open_question_by_ref,
    open_question_for_row,
    open_renewal_by_ref,
    renewal_copy,
    resync_money_bell,
    resync_renewal_bell,
)
from app.ai.capabilities.planner import session_resolution_view
from app.ai.capabilities.suggestions import (
    SUGGESTION_REVIEW_COMPONENT_ID,
    suggestion_review_view,
)
from app.ai.turn_context import DOMAIN_LABELS
from app.ai.view_summaries import with_summary
from app.core.db import get_db
from app.core.effects import drain_effects
from app.core.models import User
from app.core.time import today as user_today
from app.core.time import user_tz
from app.domains.assistant_actions import service as actions_service
from app.domains.assistant_actions.models import AssistantAction
from app.domains.coaching.delivery_models import has_delivery_event, record_delivery_event
from app.domains.coaching.signals import TASK_OVERDUE_SIGNAL_KIND
from app.domains.conversation.auth import get_conversation_user
from app.domains.conversation.models import (
    CONVERSATION_STATUS_JOURNAL,
    ROLE_OWNER_ACT,
    Conversation,
)
from app.domains.conversation.schemas import (
    ActionMemoryOut,
    ActionOut,
    ConversationOut,
    InvokeActionRequest,
    InvokeActionResponse,
    MessageOut,
    PendingSuggestionOut,
    SessionResolutionSeedRequest,
    TurnRequest,
)
from app.domains.conversation.service import (
    append_message,
    append_owner_act,
    clear_conversation,
    find_active_view_reference,
    find_seeded_coaching_message,
    get_active,
    get_or_create_active,
    get_or_create_journal_thread,
    list_messages,
    seed_coaching_message,
)
from app.domains.memory import service as memory_service
from app.domains.memory.models import Memory
from app.domains.planner.service import get_session_feedback, get_slot
from app.domains.suggestions import card_name, finance_renewal, finance_review, statement_unlock
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions import service as suggestions_service
from app.domains.suggestions.first_run import ensure_first_observation

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/conversation", tags=["conversation"])

# Longest the SSE stream may stay silent while Assistant work is in flight. A
# model step can take longer than a client's idle read timeout (Android's OkHttp
# defaults to 10s) and abort the turn; an SSE comment frame is a byte that
# resets that timeout and that every client ignores as a non-event.
TURN_HEARTBEAT_SECONDS = 5.0
_SSE_KEEPALIVE_FRAME = ": keep-alive\n\n"


REMEMBER_CAPABILITY = "memory.remember"


def _remembered_id(action: AssistantAction) -> str | None:
    """The memory a remember action saved: its undo forgets exactly that row.

    A private save that replaced an earlier value undoes by restoring the old
    row instead, so it names no saved id (it is never opened anyway).
    """
    if action.capability_name != REMEMBER_CAPABILITY:
        return None
    if action.undo_capability_name != "memory.forget":
        return None
    memory_id = (action.undo_params or {}).get("memory_id")
    return memory_id if isinstance(memory_id, str) else None


def _capability_label(capability_name: str) -> str:
    """The owner-facing name of an action: the capability's label.

    A stored action can name a capability that no longer exists; only then is the
    label derived from its name.
    """
    capability = get_capability_registry().get(capability_name)
    if capability is not None and capability.label:
        return capability.label
    return capability_name.replace(".", " ").replace("_", " ").capitalize()


#: The leading verb of an action's words, in the past tense, for the line that
#: reports an approved card ("Delete 'X'" -> "Deleted 'X'."), #577.
_PAST_TENSE = {
    "Archive": "Archived",
    "Cancel": "Cancelled",
    "Clear": "Cleared",
    "Complete": "Completed",
    "Defer": "Deferred",
    "Delete": "Deleted",
    "Disconnect": "Disconnected",
    "End": "Ended",
    "Finish": "Finished",
    "Forget": "Forgot",
    "Mark": "Marked",
    "Merge": "Merged",
    "Move": "Moved",
    "Remove": "Removed",
    "Reschedule": "Rescheduled",
    "Reset": "Reset",
    "Skip": "Skipped",
    "Stop": "Stopped",
    "Unlink": "Unlinked",
    "Update": "Updated",
}


def _action_words(summary: str) -> str:
    """A staged action's own words, without the card's question ("…? This cannot be undone")."""
    return summary.split("?")[0].strip().rstrip(".")


def _done_line(words: str) -> str:
    """The thread line after an approved card, in the action's own words (#577).

    It keeps the action's case (the phone read "Done — delete 'qa final check'."
    as garbled) and reads as a result: "Deleted 'QA final check'.".
    """
    verb, _, rest = words.partition(" ")
    past = _PAST_TENSE.get(verb)
    return f"{past} {rest}." if past and rest else f"Done — {words}."


def _action_out(
    action: AssistantAction, today: date, memories: dict[str, Memory] | None = None
) -> ActionOut:
    label = _capability_label(action.capability_name)
    condition = (action.undo_params or {}).get("condition")
    if action.capability_name == "health.log_episode" and isinstance(condition, str):
        # The receipt names the condition the episode landed on (#555 T10).
        label = f"{label} · {condition}"
    day = actions_service.recorded_day(action.capability_name, action.params or {})
    if day is not None:
        # A logging write names the day it landed on, so a wrong day is visible
        # (and undoable) at a glance (#555).
        label = f"{label} · {actions_service.day_phrase(day, today)}"
    memory_out: ActionMemoryOut | None = None
    if action.capability_name == REMEMBER_CAPABILITY:
        memory_id = _remembered_id(action)
        memory = (memories or {}).get(memory_id) if memory_id else None
        private = bool((action.params or {}).get("private")) or (
            memory is not None and memory.category == memory_service.PRIVATE_CATEGORY
        )
        if private:
            label = "Saved privately"
            memory_out = ActionMemoryOut(
                memory_id=memory_id, saved_under=None, private=True, active=False
            )
        elif memory is not None:
            saved_under = DOMAIN_LABELS.get(memory.domain, memory.domain)
            label = f"Saved under {saved_under}"
            memory_out = ActionMemoryOut(
                memory_id=memory.id,
                saved_under=saved_under,
                private=False,
                active=memory.status == "active",
            )
        else:
            label = "Saved"
    return ActionOut(
        id=action.id,
        capability_name=action.capability_name,
        label=label,
        status=action.status,
        undoable=action.status == "applied" and bool(action.undo_capability_name),
        memory=memory_out,
    )


async def _day_suffix(db: AsyncSession, user_id: str, action: AssistantAction | None) -> str:
    day = (
        actions_service.recorded_day(action.capability_name, action.params or {})
        if action is not None
        else None
    )
    if day is None:
        return ""
    return f" · {actions_service.day_phrase(day, await user_today(db, user_id))}"


def _confirmation_pending_id(ref: object) -> str | None:
    if not isinstance(ref, dict) or ref.get("component_id") != "assistant.confirmation":
        return None
    pending_id = (ref.get("params") or {}).get("pending_action_id")
    return pending_id if isinstance(pending_id, str) and pending_id else None


def _with_confirmation_status(ref: dict, statuses: dict[str, str]) -> dict:
    """A confirmation card's reference carrying how its pending action ended (#577)."""
    pending_id = _confirmation_pending_id(ref)
    if pending_id is None or pending_id not in statuses:
        return ref
    return {**ref, "params": {**ref["params"], "status": statuses[pending_id]}}


async def _conversation_out(
    db: AsyncSession, conversation: Conversation | None, user_id: str
) -> ConversationOut:
    messages = await list_messages(db, conversation.id) if conversation is not None else []
    today = await user_today(db, user_id)
    actions_by_message = await actions_service.list_actions_for_messages(
        db, [message.id for message in messages]
    )
    remembered_ids = [
        memory_id
        for actions in actions_by_message.values()
        for action in actions
        if (memory_id := _remembered_id(action)) is not None
    ]
    memories = await memory_service.memories_by_ids(db, user_id, remembered_ids)
    pending_ids = [
        pid
        for message in messages
        for ref in message.view_references or []
        if (pid := _confirmation_pending_id(ref)) is not None
    ]
    pending_status = await actions_service.pending_statuses(db, pending_ids)
    return ConversationOut(
        id=conversation.id if conversation is not None else "",
        status=conversation.status if conversation is not None else "active",
        messages=[
            MessageOut(
                id=message.id,
                role=message.role,
                content=message.content,
                view_references=[
                    _with_confirmation_status(ref, pending_status)
                    for ref in message.view_references or []
                ],
                attachments=message.attachments,
                actions=[
                    _action_out(action, today, memories)
                    for action in actions_by_message.get(message.id, [])
                ],
                created_at=message.created_at,
            )
            for message in messages
            # The owner's own taps are context for the model, not thread lines.
            if message.role != ROLE_OWNER_ACT
        ],
        pending_suggestions=await _pending_suggestions_out(db, user_id),
    )


async def _pending_suggestions_out(db: AsyncSession, user_id: str) -> list[PendingSuggestionOut]:
    """The user's pending bell suggestions, device-token reachable (ADR-0029).

    The Android bell reads these off ``GET /api/conversation`` because that is
    the one route the paired device token can reach; the list itself is owned
    by the suggestions domain and reuses its goal-name-aware ``list_pending``.
    """
    suggestions = await suggestions_service.list_pending(db, user_id)
    return [PendingSuggestionOut.model_validate(s) for s in suggestions]


@router.get("", response_model=ConversationOut)
async def get_conversation_route(
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
):
    # The device-token bell read is a delivery-evaluation seam: stage the
    # one-time first observation before ordinary pending suggestions are read.
    if await ensure_first_observation(db, current_user.id) is not None:
        await db.commit()
    # A read must not create a Conversation: doing so races an immediate "clear"
    # and trips the one-active-per-user index. Creation happens on the first turn.
    conversation = await get_active(db, current_user.id)
    return await _conversation_out(db, conversation, current_user.id)


@router.post("/clear", response_model=ConversationOut)
async def clear_conversation_route(
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
):
    # Read the id before clearing: a lost insert race rolls the session back,
    # which expires `current_user`, and reading it afterwards would lazy-load
    # outside the async greenlet.
    user_id = current_user.id
    conversation = await clear_conversation(db, user_id)
    return await _conversation_out(db, conversation, user_id)


@router.post("/coaching/check-backs/{suggestion_id}/seed", response_model=InvokeActionResponse)
async def seed_coaching_check_back_route(
    suggestion_id: str,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
):
    """Open a check-back: append the coach's question, keep the bell item pending.

    The bell only pulls (Ruling 20). Opening a check-back seeds a
    user-initiated conversation with the deterministic question; it does not
    resolve, consume or dismiss the overdue task.
    """
    suggestion = await suggestions_service.get_suggestion(db, current_user.id, suggestion_id)
    if suggestion is None:
        raise HTTPException(status_code=404, detail="Check-back not found")
    if suggestion.type != coaching_suggestions.COACHING_CHECK_BACK:
        raise HTTPException(
            status_code=409,
            detail={"error": "not_a_check_back", "message": "That suggestion is not a check-back."},
        )
    if suggestion.status != "pending":
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_resolved",
                "message": f"Check-back is already {suggestion.status}.",
            },
        )
    on = await user_today(db, current_user.id)
    if coaching_suggestions.is_expired(suggestion, on):
        raise HTTPException(
            status_code=409,
            detail={"error": "expired", "message": "That check-back has expired."},
        )
    parsed = suggestion.parsed_data or {}
    task_id = str(parsed.get("task_id") or "")

    from app.domains.tasks.service import get_task

    task = await get_task(db, current_user.id, task_id) if task_id else None
    if (
        task is None
        or task.deleted_at is not None
        or task.status in coaching_suggestions.CHECK_BACK_EXCLUDED_TASK_STATUSES
    ):
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_resolved",
                "message": "That task is no longer waiting for an answer.",
            },
        )
    # One `opened` per raise. The pending Suggestion is the raise's identity, so
    # an `opened` event at/after its created_at means this check-back was opened
    # before: re-opening (a re-tap, a retry, a second process) must neither
    # append a second question nor inflate the delivery metric (#183). An
    # `opened` from an older raise of the same task does not match this window.
    already_opened = suggestion.created_at is not None and await has_delivery_event(
        db,
        current_user.id,
        kind=TASK_OVERDUE_SIGNAL_KIND,
        event="opened",
        ref_type="task",
        ref_id=task.id,
        since=suggestion.created_at,
    )
    # Already opened for this raise: the question belongs in the thread once, so
    # return it wherever it sits (the thread may have moved on since) instead of
    # letting the tail-only seed append a second copy. A cleared conversation
    # has no such message and falls through to re-seed it once.
    message = (
        await find_seeded_coaching_message(db, current_user.id, suggestion.body_text)
        if already_opened
        else None
    )
    if message is None:
        message = await seed_coaching_message(
            db,
            current_user.id,
            content=suggestion.body_text,
            seed_kind=suggestion.type,
            seed_id=suggestion.id,
        )
        if not already_opened:
            # Opening is the only conversation write in the check-back loop; it
            # is also the "opened" half of the sent/opened/answered/changed
            # metric (#183). A re-open after the conversation was cleared
            # re-seeds the question but stays one `opened` for the raise.
            await record_delivery_event(
                db,
                current_user.id,
                kind=TASK_OVERDUE_SIGNAL_KIND,
                event="opened",
                ref_type="task",
                ref_id=task.id,
            )
    await db.commit()
    return InvokeActionResponse(status="executed", message_id=message.id, message=message.content)


def _format_sse(event: AssistantEvent) -> str:
    payload: dict = {"type": event.type}
    if event.type == "token":
        payload["text"] = event.text
    elif event.type in ("view", "confirmation") and event.view is not None:
        payload["view"] = with_summary(event.view.to_dict())
        if event.type == "confirmation":
            payload["pending_action_id"] = event.pending_action_id
    elif event.type == "done" and event.message is not None:
        payload["message_id"] = event.message.id
    elif event.type == "error":
        payload["message"] = event.text
    return f"event: {event.type}\ndata: {json.dumps(payload)}\n\n"


@router.post("/turn")
async def turn_route(
    req: TurnRequest,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
    llm=Depends(get_assistant_llm),
    registry=Depends(get_capability_registry),
):
    async def event_stream() -> AsyncIterator[str]:
        events = stream_turn(
            db,
            current_user.id,
            req.message,
            llm,
            registry,
            attachment=req.attachment.model_dump() if req.attachment else None,
        )
        # Pull one event at a time through a pending task so a slow model step
        # can be interrupted by a comment frame. `wait_for(anext(events))` is not
        # usable here: its timeout cancels the underlying generator, aborting
        # the turn (and rolling back its current step) instead of keeping it alive.
        pending: asyncio.Task | None = None
        try:
            while True:
                if pending is None:
                    pending = asyncio.ensure_future(anext(events))
                done, _ = await asyncio.wait({pending}, timeout=TURN_HEARTBEAT_SECONDS)
                if not done:
                    yield _SSE_KEEPALIVE_FRAME
                    continue
                current, pending = pending, None
                try:
                    event = current.result()
                except StopAsyncIteration:
                    break
                yield _format_sse(event)
        finally:
            # A client disconnect cancels this generator mid-wait: cancel the
            # in-flight model step and close the turn generator, so the turn
            # unwinds (and its session rolls back) instead of leaking. The turn
            # commits before every model call (ADR-0063), so only the step in
            # flight is lost; earlier tool writes keep their AssistantAction.
            # Shielded: a disconnect is an anyio cancel scope, which cancels every
            # later await too, so without the shield the turn's own cleanup (its
            # telemetry flush, its rollback) would be cut off halfway and leave the
            # SQLite connection holding the write lock (#570).
            with anyio.CancelScope(shield=True):
                if pending is not None:
                    pending.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await pending
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    await events.aclose()
        # Persist the turn before the client learns about its effects, so a
        # refetch triggered by those effects cannot race the commit. Earlier
        # steps already committed; this one saves the reply and the last step.
        await db.commit()
        # A streamed response cannot carry the effects header (the response line
        # is already sent), so declared effects ride their own event.
        effects = drain_effects()
        if effects:
            yield (
                "event: data_changed\n"
                f"data: {json.dumps({'type': 'data_changed', 'effects': effects})}\n\n"
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/session-resolution", response_model=InvokeActionResponse)
async def seed_session_resolution_route(
    req: SessionResolutionSeedRequest,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
):
    """Seed an assistant turn that renders the session-resolution Pane.

    The `focus_checkin` notification deep-links to `/` carrying the existing
    `slot_id`; the shell calls this route so the check-in starts a Conversation
    instead of a route. The native Android check-in still keys off the
    ``kind=focus_checkin`` + ``slot_id`` FCM data, so it is unaffected.
    """
    block = await get_slot(db, current_user.id, req.slot_id)
    if block is None:
        raise HTTPException(status_code=404, detail="Slot not found")
    if block.block_type != "focus" or block.status not in (
        "planned",
        "done",
    ):
        raise HTTPException(
            status_code=409, detail="Session resolution is not available for this slot"
        )

    conversation = await get_or_create_active(db, current_user.id)
    feedback = await get_session_feedback(db, current_user.id, block.id)
    view = session_resolution_view(block, feedback, await user_tz(db, current_user.id))

    # Re-tapping the notification (or a StrictMode double-effect) should not stack
    # duplicate prompts: reuse the latest assistant message when it already shows
    # this same session.
    for message in reversed(await list_messages(db, conversation.id)):
        if message.role != "assistant":
            continue
        for ref in message.view_references or []:
            if (
                ref.get("component_id") == view.component_id
                and (ref.get("params") or {}).get("block", {}).get("id") == block.id
            ):
                return InvokeActionResponse(status="executed", message_id=message.id, views=[ref])
        break

    message = await append_message(
        db,
        conversation.id,
        "assistant",
        f"How did '{block.title}' go?",
        view_references=[view.to_dict()],
    )
    return InvokeActionResponse(
        status="executed",
        message_id=message.id,
        views=[view.to_dict()],
    )


_SEED_SUGGESTION_TITLE_LIMIT = 120


def _seed_suggestion_title(suggestion) -> str:
    """The suggestion's short name for the seed copy: one line, bounded."""
    title = " ".join(
        str((suggestion.parsed_data or {}).get("title") or suggestion.body_text or "").split()
    )
    if len(title) <= _SEED_SUGGESTION_TITLE_LIMIT:
        return title
    return title[: _SEED_SUGGESTION_TITLE_LIMIT - 1].rstrip() + "…"


@router.post("/suggestions/{suggestion_id}/open", response_model=InvokeActionResponse)
async def open_suggestion_route(
    suggestion_id: str,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
):
    """Open a bell suggestion for review in the Conversation.

    Seeds an assistant message carrying the ``suggestions.review`` Pane, so the
    review lives in the rail: the user can ask for changes in chat, edit the Pane
    directly, then approve or dismiss. User-initiated by definition (the bell only
    pulls), idempotent while this suggestion is the latest review reference, and
    never used for a check-back (which keeps its own answer flow).
    """
    suggestion = await suggestions_service.get_suggestion_with_goal(
        db, current_user.id, suggestion_id
    )
    if suggestion is None or suggestion.type in suggestions_service.RETIRED_SUGGESTION_TYPES:
        raise HTTPException(status_code=404, detail="Suggestion not found")
    if suggestion.status != "pending":
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_resolved",
                "message": f"Suggestion is already {suggestion.status}.",
            },
        )
    if statement_unlock.is_statement_unlock(suggestion.type) or card_name.is_card_name(
        suggestion.type
    ):
        # A private fact or a password must never be typed to the LLM: this item
        # never seeds a chat. The bell answers it in place. A card's name question
        # (#563) is answered in place too, with one name field.
        raise HTTPException(
            status_code=409,
            detail={
                "error": "answer_in_bell",
                "message": "Answer this in the bell; it never opens a chat.",
            },
        )
    if finance_review.is_finance_review(suggestion.type):
        # A Money question opens its own Pane (the payment and its answers),
        # not the generic suggestion review.
        return await _open_finance_review_item(db, current_user.id, suggestion)
    if finance_renewal.is_finance_renewal(suggestion.type):
        # A renewal prompt opens its own Pane (the Bill, its value, the four answers).
        return await _open_finance_renewal_item(db, current_user.id, suggestion)
    if suggestion.type == coaching_suggestions.COACHING_CHECK_BACK:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "open_a_check_back",
                "message": "Check-backs open through their own seed.",
            },
        )
    on = await user_today(db, current_user.id)
    if coaching_suggestions.is_expired(suggestion, on):
        raise HTTPException(
            status_code=409,
            detail={"error": "expired", "message": "That suggestion has expired."},
        )

    view = suggestion_review_view(suggestion)
    # Only the Panel Set that is actually on screen counts: a later view-bearing
    # turn (e.g. "show my tasks") closed the review, so re-opening must append a
    # fresh seed message rather than early-return a message the Pane never shows.
    active = await find_active_view_reference(
        db,
        current_user.id,
        component_id=SUGGESTION_REVIEW_COMPONENT_ID,
        match=lambda params: ((params.get("suggestion") or {}).get("id")) == suggestion.id,
    )
    if active is not None:
        message, _reference = active
        # A re-tap must not stack prompts. Return a freshly rendered view (never
        # the stored one) so the Pane shows the suggestion's current state.
        return InvokeActionResponse(
            status="executed", message_id=message.id, views=[view.to_dict()]
        )

    conversation = await get_or_create_active(db, current_user.id)
    title = _seed_suggestion_title(suggestion)
    message = await append_message(
        db,
        conversation.id,
        "assistant",
        (
            f"Let's review this suggestion: “{title}”. I can change it for you — for "
            "example “make it repeat daily”, “set priority to 2”, or “schedule it "
            "tomorrow” — or you can edit it on the right. Approve it when it looks right."
        ),
        view_references=[view.to_dict()],
    )
    await db.commit()
    return InvokeActionResponse(status="executed", message_id=message.id, views=[view.to_dict()])


# --- Money questions (finance_review) ------------------------------------------


async def _seed_finance_review(
    db: AsyncSession, user_id: str, transaction_id: str, ref: dict
) -> InvokeActionResponse:
    """Seed (or re-show) the ``finance.review`` Pane for one open question.

    Idempotent like the suggestion review: while the active Panel Set already
    shows this question (same ``ref``), a re-tap returns a freshly rendered view
    instead of stacking a second prompt. User-initiated by definition.
    """
    view = (await finance_review_view(db, user_id, transaction_id)).to_dict()
    active = await find_active_view_reference(
        db,
        user_id,
        component_id=FINANCE_REVIEW_COMPONENT_ID,
        match=lambda params: params.get("ref") == ref,
    )
    if active is not None:
        message, _reference = active
        return InvokeActionResponse(status="executed", message_id=message.id, views=[view])
    conversation = await get_or_create_active(db, user_id)
    message = await append_message(
        db, conversation.id, "assistant", money_review_copy(view), view_references=[view]
    )
    await db.commit()
    return InvokeActionResponse(status="executed", message_id=message.id, views=[view])


async def _open_finance_review_item(
    db: AsyncSession, user_id: str, suggestion
) -> InvokeActionResponse:
    parsed = suggestion.parsed_data or {}
    found = await open_question_by_ref(
        db, user_id, str(parsed.get("ref_type") or ""), str(parsed.get("ref_id") or "")
    )
    if found is None:
        # Answered elsewhere since the bell last synced: resolve the stale item
        # now so the bell drops it, then say so.
        await resync_money_bell(db, user_id)
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_resolved",
                "message": "That Money question was already answered.",
            },
        )
    transaction_id, ref = found
    return await _seed_finance_review(db, user_id, transaction_id, ref)


@router.post("/finance/transactions/{transaction_id}/review", response_model=InvokeActionResponse)
async def open_finance_review_route(
    transaction_id: str,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
):
    """Open a Money "Needs a look" row in the Conversation (the bell's review, too).

    The Money feed's waiting rows open the same ``finance.review`` Pane a bell
    item does, so there is one review surface. A row waiting on its account's
    question opens that account's question (shown on the row tapped).
    """
    user_id = current_user.id
    try:
        ref = await open_question_for_row(db, user_id, transaction_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Transaction not found") from exc
    if ref is None:
        raise HTTPException(
            status_code=409,
            detail={"error": "not_waiting", "message": "That payment doesn't need a look."},
        )
    return await _seed_finance_review(db, user_id, transaction_id, ref)


# --- Renewal prompts (finance_renewal) -----------------------------------------


async def _open_finance_renewal_item(
    db: AsyncSession, user_id: str, suggestion
) -> InvokeActionResponse:
    """Seed (or re-show) the ``finance.renewal`` Pane for one pending prompt.

    Idempotent like the Money review: while the active Panel Set already shows
    this (Bill, cycle), a re-tap returns a freshly rendered view instead of
    stacking a second prompt. User-initiated by definition: the bell only pulls,
    and the prompt is never prepended to a chat reply (Ruling 20).
    """
    parsed = suggestion.parsed_data or {}
    bill_id, cycle = str(parsed.get("bill_id") or ""), str(parsed.get("cycle") or "")
    if not await open_renewal_by_ref(db, user_id, bill_id, cycle):
        # Stopped, deleted or answered elsewhere since the bell last synced:
        # resolve the stale item now so the bell drops it, then say so.
        await resync_renewal_bell(db, user_id, bill_id)
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_resolved",
                "message": "That renewal was already answered.",
            },
        )
    view = (await finance_renewal_view(db, user_id, bill_id, cycle)).to_dict()
    active = await find_active_view_reference(
        db,
        user_id,
        component_id=FINANCE_RENEWAL_COMPONENT_ID,
        match=lambda params: (
            (params.get("bill") or {}).get("id") == bill_id and params.get("cycle") == cycle
        ),
    )
    if active is not None:
        message, _reference = active
        return InvokeActionResponse(status="executed", message_id=message.id, views=[view])
    conversation = await get_or_create_active(db, user_id)
    message = await append_message(
        db, conversation.id, "assistant", renewal_copy(view), view_references=[view]
    )
    await db.commit()
    return InvokeActionResponse(status="executed", message_id=message.id, views=[view])


def _unknown_params(input_schema, params: dict) -> list[str]:
    """Param keys the Capability's input schema does not declare."""
    return sorted(set(params) - set(input_schema.model_fields))


@router.post("/actions/invoke", response_model=InvokeActionResponse)
async def invoke_action_route(
    req: InvokeActionRequest,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
    registry=Depends(get_capability_registry),
):
    """Invoke a View Component action's allowlisted Capability through trust.

    The View Component's registry entry is the allowlist: an action id absent
    from it is rejected even when the Capability exists. Params are validated
    against the Capability's ``input_schema`` before the trust spine runs, so
    write auto-applies (and records undo) and destructive stages a pending
    action exactly as an assistant tool call would.

    An **ambient** action records the same trust action and undo but appends no
    assistant marker message: the response carries ``action_id`` and the View
    Component's own toast offers Undo (``POST /actions/{id}/undo``). A
    Capability rejecting its payload with ``ValueError`` is a 422 and a missing
    owned record (``LookupError``) is a 404, never a 500.
    """
    spec = get_view_component_spec(req.component_id)
    if spec is None:
        raise HTTPException(status_code=404, detail="Unknown View Component")
    action = spec.actions.get(req.action_id)
    if action is None:
        raise HTTPException(
            status_code=404,
            detail=f"Action '{req.action_id}' is not available on '{req.component_id}'",
        )
    capability = registry.get(action.capability)
    if capability is None:
        raise HTTPException(status_code=409, detail="That capability is no longer available")

    unknown = _unknown_params(capability.input_schema, req.params)
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown parameter(s): {', '.join(unknown)}")
    try:
        params = capability.input_schema.model_validate(req.params)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid action parameters") from exc

    conversation = await get_or_create_active(db, current_user.id)
    try:
        outcome = await trust.execute(
            db,
            user_id=current_user.id,
            conversation_id=conversation.id,
            capability=capability,
            params=params,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if outcome.outcome is trust.TrustOutcome.noop:
        # A destructive predicate matched nothing; report it rather than opening
        # a confirmation the user cannot act on.
        return InvokeActionResponse(status="nothing_matched", message=outcome.message)

    if outcome.outcome is trust.TrustOutcome.staged:
        pending = outcome.pending
        view = confirmation_view(pending)
        return InvokeActionResponse(
            status="pending",
            pending_action_id=pending.id,
            views=[view.to_dict()],
        )

    result = outcome.result
    views = [view.to_dict() for view in result.views]
    message_id: str | None = None
    if outcome.action is not None and not action.ambient:
        # Link the recorded write to a quiet marker in the thread so the user
        # can undo it, mirroring how a turn persists its assistant message. An
        # ambient action skips this: its View Component owns the undo affordance.
        suffix = await _day_suffix(db, current_user.id, outcome.action)
        line = f"{trust.summarize(capability, params)}{suffix}."
        # The tap is the owner's act: the next turn must not read it as a change
        # the model made unasked (#577).
        await append_owner_act(db, conversation.id, f"I tapped this on the card: {line}")
        message = await append_message(
            db,
            conversation.id,
            "assistant",
            line,
            view_references=views,
            capability_calls=[capability.name],
        )
        outcome.action.message_id = message.id
        await db.flush()
        message_id = message.id
    # Commit before responding so the declared effects are durable when the
    # client receives the X-Data-Effects header and refetches.
    await db.commit()
    return InvokeActionResponse(
        status="executed",
        message_id=message_id,
        action_id=outcome.action.id if outcome.action is not None else None,
        views=views,
        output=result.output,
    )


async def _load_pending_or_404(db: AsyncSession, user_id: str, pending_id: str):
    pending = await actions_service.get_active_pending(db, pending_id)
    if pending is None or pending.user_id != user_id:
        raise HTTPException(status_code=404, detail="Pending action not found")
    return pending


async def _resolve_suggestion_or_404(db: AsyncSession, user_id: str, suggestion_id: str):
    """Look up an owned bell suggestion for the approve/reject routes.

    The Android bell resolves suggestion cards through the same
    ``pending-actions/{id}/approve|reject`` route it uses for staged destructive
    actions (#132), so this is the second id space that route resolves.
    """
    suggestion = await suggestions_service.get_suggestion(db, user_id, suggestion_id)
    if suggestion is None:
        raise HTTPException(status_code=404, detail="Suggestion not found")
    return suggestion


async def _execute_suggestion(db: AsyncSession, user_id: str, suggestion_id: str, *, reject: bool):
    suggestion = await _resolve_suggestion_or_404(db, user_id, suggestion_id)
    if suggestion.status != "pending":
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_resolved",
                "message": f"Suggestion is already {suggestion.status}",
            },
        )
    if reject:
        await suggestions_service.dismiss_suggestion(db, suggestion)
        await db.commit()
        return {"status": "rejected"}
    if coaching_suggestions.is_opened_not_approved(suggestion.type):
        # A check-back or a Money question is opened into the Conversation, not
        # approved. The Android bell's generic Approve affordance is replaced in #190.
        raise HTTPException(
            status_code=409,
            detail={
                "error": "opened_not_approved",
                "message": "Open it to answer it; it is not approved.",
            },
        )
    try:
        created = await suggestions_service.approve_suggestion(db, suggestion)
    except IntegrityError as exc:
        raise HTTPException(
            status_code=400, detail={"error": "integrity", "message": str(exc)}
        ) from exc
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid suggestion data") from exc
    await db.commit()
    return {"status": "approved", "created_record": created}


#: The journal's notes table, named rather than imported: the conversation
#: domain must not import the journal domain (it would close a domain cycle).
_JOURNAL_NOTES = table(
    "journal_notes",
    column("id"),
    column("user_id"),
    column("entry_date", Date),
    column("pending_action_id"),
    column("assistant_action_id"),
)


async def _journal_thread_of(
    db: AsyncSession,
    user_id: str,
    conversation_id: str | None,
    *,
    pending_id: str | None = None,
    action_id: str | None = None,
) -> str | None:
    """The hidden journal thread a staged or applied action belongs to.

    ``None`` means the journal did not make it. Otherwise it is the action's
    own thread, or, when a Journal note holds the action (``pending_id`` or
    ``action_id``) but no thread was recorded (a row from before every margin
    tap ran in the thread), the note's day thread, created if missing. Approve,
    reject and undo all classify through this, so they agree.
    """
    if conversation_id is not None:
        conversation = await db.get(Conversation, conversation_id)
        if (
            conversation is not None
            and conversation.user_id == user_id
            and conversation.status == CONVERSATION_STATUS_JOURNAL
        ):
            return conversation.id
    held_by = []
    if pending_id is not None:
        held_by.append(_JOURNAL_NOTES.c.pending_action_id == pending_id)
    if action_id is not None:
        held_by.append(_JOURNAL_NOTES.c.assistant_action_id == action_id)
    if not held_by:
        return None
    entry_date = await db.scalar(
        select(_JOURNAL_NOTES.c.entry_date)
        .where(_JOURNAL_NOTES.c.user_id == user_id, or_(*held_by))
        .limit(1)
    )
    if entry_date is None:
        return None
    return (await get_or_create_journal_thread(db, user_id, entry_date)).id


async def _execute_pending(
    db: AsyncSession,
    registry,
    user_id: str,
    pending_id: str,
    *,
    reject: bool,
) -> dict:
    pending = await _load_pending_or_404(db, user_id, pending_id)
    consumed = await actions_service.consume_pending(
        db,
        pending_id=pending_id,
        resolution=actions_service.PENDING_REJECTED if reject else actions_service.PENDING_APPROVED,
    )
    if consumed is None:
        # Lost the race (or it expired between the check and the consume).
        raise HTTPException(status_code=409, detail="This action has already been handled")

    # A write the journal staged belongs to the day's hidden journal thread:
    # approving or rejecting it from the Journal margin runs there, records
    # there, and posts nothing into the user's Conversation (ADR-0059 §6).
    journal_thread_id = await _journal_thread_of(
        db, user_id, pending.conversation_id, pending_id=pending.id
    )
    from_journal = journal_thread_id is not None
    if reject:
        if not from_journal:
            conversation = await get_or_create_active(db, user_id)
            await append_owner_act(
                db,
                conversation.id,
                f"I cancelled this on the card: {_action_words(pending.summary)}.",
            )
            await append_message(db, conversation.id, "assistant", "Okay, I won't do that.")
        await db.commit()
        return {"status": "rejected"}
    conversation_id = journal_thread_id or (await get_or_create_active(db, user_id)).id

    capability = registry.get(pending.capability_name)
    if capability is None:
        raise HTTPException(status_code=409, detail="That capability is no longer available")
    params = capability.input_schema.model_validate(pending.params)
    try:
        result = await trust.run_capability(
            db,
            user_id=user_id,
            conversation_id=conversation_id,
            capability=capability,
            params=params,
        )
    except Exception:
        logger.exception(
            "Approved pending action failed pending_id=%s user=%s", pending_id, user_id
        )
        raise HTTPException(status_code=500, detail="Could not apply that action") from None

    message = None
    if not from_journal:
        # The owner's approval comes first and the line records the call that
        # ran, so a later turn reads it as the owner's approved act, done (#564,
        # #577; phone, 14 Dec: "still waiting for your approval", then "I called
        # the delete tool without a clear confirmation").
        words = _action_words(pending.summary)
        await append_owner_act(db, conversation_id, f"I approved this on the card: {words}.")
        message = await append_message(
            db,
            conversation_id,
            "assistant",
            _done_line(words),
            view_references=[view.to_dict() for view in result.views],
            capability_calls=[pending.capability_name],
        )
    # An approved destructive action runs through the same trust seam as an
    # auto-applied write, so record its UndoSpec and link it to the confirmation
    # message. That is what makes the Conversation offer undo for it.
    if result.undo is not None:
        action = await actions_service.record_action(
            db,
            user_id=user_id,
            conversation_id=conversation_id,
            capability_name=pending.capability_name,
            params=pending.params,
            undo_capability_name=result.undo.capability,
            undo_params=result.undo.params,
        )
        action.message_id = message.id if message is not None else None
        await db.flush()
    # Commit before responding so the declared effects are durable when the
    # client receives the X-Data-Effects header and refetches.
    await db.commit()
    return {
        "status": "approved",
        "message_id": message.id if message is not None else None,
        "output": result.output,
        "views": [view.to_dict() for view in result.views],
    }


async def _resolve_pending_or_suggestion(
    db: AsyncSession, registry, user_id: str, pending_id: str, *, reject: bool
) -> dict:
    """Resolve one id against either id space the bell can hand back.

    A staged destructive ``PendingAction`` is preferred; when none matches, the
    id is treated as a bell ``Suggestion``. A suggestion resolve never touches
    the Conversation thread (the sheet closes on its own), so unlike the
    destructive path it does not append a marker message.
    """
    pending = await actions_service.get_active_pending(db, pending_id)
    if pending is not None and pending.user_id == user_id:
        return await _execute_pending(db, registry, user_id, pending_id, reject=reject)

    suggestion = await suggestions_service.get_suggestion(db, user_id, pending_id)
    if suggestion is not None:
        return await _execute_suggestion(db, user_id, pending_id, reject=reject)

    raise HTTPException(status_code=404, detail="Pending action not found")


@router.post("/pending-actions/{pending_id}/approve")
async def approve_pending_action_route(
    pending_id: str,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
    registry=Depends(get_capability_registry),
):
    return await _resolve_pending_or_suggestion(
        db, registry, current_user.id, pending_id, reject=False
    )


@router.post("/pending-actions/{pending_id}/reject")
async def reject_pending_action_route(
    pending_id: str,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
    registry=Depends(get_capability_registry),
):
    return await _resolve_pending_or_suggestion(
        db, registry, current_user.id, pending_id, reject=True
    )


@router.post("/actions/{action_id}/undo")
async def undo_action_route(
    action_id: str,
    current_user: User = Depends(get_conversation_user),
    db: AsyncSession = Depends(get_db),
    registry=Depends(get_capability_registry),
):
    action = await actions_service.get_action(db, action_id)
    if action is None or action.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Action not found")
    if action.status != "applied":
        raise HTTPException(status_code=409, detail="This action has already been undone")
    if not action.undo_capability_name:
        raise HTTPException(status_code=409, detail="This action can't be undone")

    capability = registry.get(action.undo_capability_name)
    if capability is None:
        raise HTTPException(status_code=409, detail="That capability is no longer available")
    params = capability.input_schema.model_validate(action.undo_params or {})
    # Undo from the Journal margin reverses a write the journal made in the
    # day's hidden thread; it runs there and posts nothing into the user's
    # Conversation (ADR-0059 §6).
    journal_thread_id = await _journal_thread_of(
        db, current_user.id, action.conversation_id, action_id=action.id
    )
    from_journal = journal_thread_id is not None
    conversation_id = journal_thread_id or (await get_or_create_active(db, current_user.id)).id
    try:
        result = await trust.run_capability(
            db,
            user_id=current_user.id,
            conversation_id=conversation_id,
            capability=capability,
            params=params,
        )
    except Exception:
        logger.exception("Undo failed action_id=%s user=%s", action_id, current_user.id)
        raise HTTPException(status_code=500, detail="Could not undo that action") from None

    await actions_service.mark_undone(db, action)
    message_id: str | None = None
    if action.message_id is not None and not from_journal:
        # An undo can legitimately write nothing: a lenient restore (suggestion
        # already reviewed elsewhere) reports ``restored: False``. Say that instead
        # of claiming an undo that did not happen.
        wrote = not (isinstance(result.output, dict) and result.output.get("restored") is False)
        label = _capability_label(action.capability_name).lower()
        content = (
            f"Undone — {label}."
            if wrote
            else f"Couldn't undo — {label}: it has already been reviewed."
        )
        # An ambient write has no marker message, so its undo is silent too: the
        # board's toast owns the affordance and the Conversation stays clean.
        await append_owner_act(
            db,
            conversation_id,
            f"I tapped Undo on: {_capability_label(action.capability_name)}.",
        )
        message = await append_message(
            db,
            conversation_id,
            "assistant",
            content,
            view_references=[view.to_dict() for view in result.views],
            capability_calls=[capability.name],
        )
        message_id = message.id
    await db.commit()
    return {
        "status": "undone",
        "message_id": message_id,
        "views": [view.to_dict() for view in result.views],
    }
