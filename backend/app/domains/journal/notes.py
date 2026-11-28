"""Journal notes: the Journal margin's read side and the owner's one-tap choices.

The reader (``app.ai.journal_reader``) writes every ``JournalNote``. This module
lists a day's notes for the margin and runs a tapped choice (ADR-0059). It adds
no second undo ledger: Undo is ``POST /api/conversation/actions/{id}/undo`` and
Approve/Reject are ``/api/conversation/pending-actions/{id}/...``. The list read
*derives* what those routes did:

- a ``done`` note whose ``AssistantAction`` was undone reads as ``undone``;
- a ``needs_ok`` note whose staged ``PendingAction`` was answered reads as
  ``resolved`` (its ``resolution`` is ``approved``) or ``declined`` (``rejected``,
  expired, or the row is gone), and the derived state is saved on the note;
- the label reads the live record (``ref_type``/``ref_id``), so a change agreed
  in Discuss shows on the same note.
"""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.assistant_actions import service as actions_service
from app.domains.conversation.models import CONVERSATION_STATUS_JOURNAL, Conversation
from app.domains.journal.models import (
    NOTE_STATE_DECLINED,
    NOTE_STATE_DONE,
    NOTE_STATE_NEEDS_OK,
    NOTE_STATE_RESOLVED,
    NOTE_STATE_UNDONE,
    JournalNote,
)
from app.domains.journal.schemas import (
    JournalNoteChoice,
    JournalNoteResponse,
    JournalNotesResponse,
)

logger = logging.getLogger(__name__)

# Capability namespace -> the ``ref_type`` its output id is recorded under.
_REF_TYPES = {
    "tasks": "task",
    "fitness": "workout",
    "nutrition": "meal",
    "sleep": "sleep",
    "events": "event",
    "learnings": "learning",
}


class NoteError(Exception):
    """A choose that cannot run; ``status_code`` is the HTTP status the route uses."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


async def _live_label(db: AsyncSession, user_id: str, note: JournalNote) -> str:
    """The note's label from the record it is about, else the stored label."""
    if not note.ref_type or not note.ref_id:
        return note.label
    if note.ref_type == "task":
        from app.domains.tasks.models import Task

        task = await db.scalar(
            select(Task).where(
                Task.id == note.ref_id, Task.user_id == user_id, Task.deleted_at.is_(None)
            )
        )
        if task is not None:
            return f"Task: {task.title}"
    return note.label


async def _pending_outcome(db: AsyncSession, note: JournalNote) -> str | None:
    """``resolved`` / ``declined`` once the note's own staged action was answered.

    Read from that ``PendingAction`` alone: approve/reject record its
    ``resolution``. An open one leaves the note waiting; an expired one, or a row
    that no longer exists, reads as declined.
    """
    if note.pending_action_id is None:
        return None
    if await actions_service.get_active_pending(db, note.pending_action_id) is not None:
        return None
    pending = await actions_service.get_pending(db, note.pending_action_id)
    if pending is not None and pending.resolution == actions_service.PENDING_APPROVED:
        return NOTE_STATE_RESOLVED
    return NOTE_STATE_DECLINED


async def _derive_state(db: AsyncSession, note: JournalNote) -> None:
    if note.state == NOTE_STATE_DONE and note.assistant_action_id:
        action = await actions_service.get_action(db, note.assistant_action_id)
        if action is not None and action.status == "undone":
            note.state = NOTE_STATE_UNDONE
    elif note.state == NOTE_STATE_NEEDS_OK:
        outcome = await _pending_outcome(db, note)
        if outcome is not None:
            note.state = outcome


def _response(note: JournalNote, label: str) -> JournalNoteResponse:
    return JournalNoteResponse(
        id=note.id,
        date=note.entry_date,
        source_line=note.source_line,
        state=note.state,  # type: ignore[arg-type]
        label=label,
        ref_type=note.ref_type,
        ref_id=note.ref_id,
        assistant_action_id=note.assistant_action_id,
        pending_action_id=note.pending_action_id if note.state == NOTE_STATE_NEEDS_OK else None,
        choices=[JournalNoteChoice.model_validate(c) for c in (note.choices or [])]
        if note.state == NOTE_STATE_NEEDS_OK
        else [],
        chosen_choice_id=note.chosen_choice_id,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


async def list_notes(db: AsyncSession, user_id: str, entry_date: date) -> JournalNotesResponse:
    """Every note on one day's entry, oldest first, with derived state and live labels."""
    notes = list(
        (
            await db.scalars(
                select(JournalNote)
                .where(JournalNote.user_id == user_id, JournalNote.entry_date == entry_date)
                .order_by(JournalNote.created_at.asc(), JournalNote.id.asc())
            )
        ).all()
    )
    for note in notes:
        await _derive_state(db, note)
    await db.flush()
    responses = []
    for note in notes:
        await db.refresh(note)
        responses.append(_response(note, await _live_label(db, user_id, note)))
    return JournalNotesResponse(date=entry_date, notes=responses)


async def _journal_thread_id(db: AsyncSession, user_id: str, entry_date: date) -> str | None:
    return await db.scalar(
        select(Conversation.id).where(
            Conversation.user_id == user_id,
            Conversation.status == CONVERSATION_STATUS_JOURNAL,
            Conversation.journal_day == entry_date,
        )
    )


def _ref_from_output(capability_name: str, output: object) -> tuple[str | None, str | None]:
    ref_type = _REF_TYPES.get(capability_name.split(".", 1)[0])
    if ref_type is None or not isinstance(output, dict):
        return None, None
    ref_id = output.get("id") or output.get(f"{ref_type}_id")
    if not isinstance(ref_id, str):
        return None, None
    return ref_type, ref_id


async def choose(
    db: AsyncSession,
    user_id: str,
    note_id: str,
    choice_id: str,
    registry,
) -> JournalNoteResponse:
    """Run the tapped choice of a ``needs_ok`` note through the trust spine.

    Exactly as a Conversation turn would: a write applies at once and records an
    ``AssistantAction`` (the note becomes ``done`` with Undo); a destructive
    capability is staged as a ``PendingAction`` (the note stays ``needs_ok`` with
    Approve/Reject); a "leave it" choice runs nothing (``declined``). A
    capability that rejects the choice is a ``NoteError`` (``409`` for a missing
    record, ``422`` otherwise) and the note stays open. The caller commits, or
    rolls back on a ``NoteError``.
    """
    from app.ai import trust
    from app.ai.capabilities.contract import PermissionScope

    note = await db.scalar(
        select(JournalNote).where(JournalNote.id == note_id, JournalNote.user_id == user_id)
    )
    if note is None:
        raise NoteError(404, "Note not found")
    if note.state != NOTE_STATE_NEEDS_OK or not note.choices:
        raise NoteError(409, "This note is not waiting for a choice")
    raw = next((c for c in note.choices if c.get("id") == choice_id), None)
    if raw is None:
        raise NoteError(400, "Unknown choice")
    choice = JournalNoteChoice.model_validate(raw)

    if choice.capability is None:
        note.state = NOTE_STATE_DECLINED
        note.chosen_choice_id = choice.id
        note.choices = []
        await db.flush()
        await db.refresh(note)
        write_effect(EffectResource.journal)
        return _response(note, await _live_label(db, user_id, note))

    capability = registry.get(choice.capability)
    if capability is None:
        raise NoteError(409, "That capability is no longer available")
    try:
        params = capability.input_schema.model_validate(choice.params)
    except ValueError as exc:
        raise NoteError(400, "That choice has invalid parameters") from exc

    try:
        outcome = await trust.execute(
            db,
            user_id=user_id,
            conversation_id=await _journal_thread_id(db, user_id, note.entry_date),
            capability=capability,
            params=params,
        )
    except LookupError as exc:
        # The record the choice names is gone. The route rolls back anything
        # the capability wrote before it failed.
        raise NoteError(409, str(exc) or "That record no longer exists") from exc
    except Exception as exc:
        logger.warning("Journal note choice failed note=%s capability=%s", note.id, capability.name)
        raise NoteError(422, str(exc) or "That choice could not be applied") from exc
    note.chosen_choice_id = choice.id
    if outcome.outcome is trust.TrustOutcome.staged and outcome.pending is not None:
        note.pending_action_id = outcome.pending.id
    elif outcome.outcome is trust.TrustOutcome.noop:
        raise NoteError(409, outcome.message or "Nothing to change")
    else:
        if capability.permission_scope is PermissionScope.write and outcome.action is not None:
            note.assistant_action_id = outcome.action.id
            note.state = NOTE_STATE_DONE
        else:
            note.state = NOTE_STATE_RESOLVED
        if outcome.result is not None:
            ref_type, ref_id = _ref_from_output(choice.capability, outcome.result.output)
            if ref_type is not None:
                note.ref_type, note.ref_id = ref_type, ref_id
    note.choices = []
    await db.flush()
    await db.refresh(note)
    write_effect(EffectResource.journal)
    return _response(note, await _live_label(db, user_id, note))
