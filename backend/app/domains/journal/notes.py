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
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.assistant_actions import service as actions_service
from app.domains.conversation.service import get_or_create_journal_thread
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


# Output ids that link to something else, never the record a write produced.
_LINK_IDS = ("goal_id", "series_id", "list_id", "conversation_id", "message_id")


def ref_from_output(capability_name: str, output: object) -> tuple[str | None, str | None]:
    """The record a write produced: ``task_id`` first, else its first own ``*_id``.

    The one place a note's ``ref_type``/``ref_id`` is derived, for the reader's
    own writes and for a tapped choice. A ``log_id`` is named for the
    Capability's namespace (``fitness``), since a bare "log" says nothing about
    what the margin note is about.
    """
    if not isinstance(output, dict):
        return None, None
    task_id = output.get("task_id")
    if isinstance(task_id, str) and task_id:
        return "task", task_id
    for key, value in output.items():
        if key in _LINK_IDS or not key.endswith("_id"):
            continue
        if isinstance(value, str) and value:
            ref_type = capability_name.split(".")[0] if key == "log_id" else key[: -len("_id")]
            return ref_type, value
    return None, None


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
            # Always the day's hidden thread, created if no read made it yet:
            # the recorded action or staged write then carries the thread, so
            # undo / approve / reject from the margin stay quiet (ADR-0059 §6).
            conversation_id=(await get_or_create_journal_thread(db, user_id, note.entry_date)).id,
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
            ref_type, ref_id = ref_from_output(choice.capability, outcome.result.output)
            if ref_type is not None:
                note.ref_type, note.ref_id = ref_type, ref_id
    note.choices = []
    await db.flush()
    await db.refresh(note)
    write_effect(EffectResource.journal)
    return _response(note, await _live_label(db, user_id, note))


# --- Settling a note from the Conversation (journal.settle_note) ---------------
#
# The rail's way to do what the margin buttons do: accept (run the note's one
# choice, optionally with edited params), or dismiss (leave it alone). It reuses
# the choice lookup and params check ``choose`` uses. Unlike ``choose`` it records
# no AssistantAction of its own for the inner write: the one ``journal.settle_note``
# action is the single Undo, and it carries the inner write's undo and the note's
# earlier state.


@dataclass
class SettleOutcome:
    """What a settle did; ``changed`` False means nothing was touched (say why)."""

    message: str
    changed: bool = False
    note: JournalNoteResponse | None = None
    undo_params: dict[str, Any] = field(default_factory=dict)


def _snapshot(note: JournalNote) -> dict[str, Any]:
    return {
        "state": note.state,
        "choices": list(note.choices or []),
        "chosen_choice_id": note.chosen_choice_id,
        "pending_action_id": note.pending_action_id,
        "assistant_action_id": note.assistant_action_id,
        "ref_type": note.ref_type,
        "ref_id": note.ref_id,
    }


_STATE_WORDS = {
    NOTE_STATE_DONE: "already done",
    NOTE_STATE_RESOLVED: "already settled",
    NOTE_STATE_DECLINED: "already left alone",
    NOTE_STATE_UNDONE: "already undone",
}


async def settle(
    db: AsyncSession,
    user_id: str,
    note_id: str,
    action: str,
    registry,
    *,
    choice_id: str | None = None,
    params: dict[str, Any] | None = None,
) -> SettleOutcome:
    """Accept or dismiss one note. Never raises for a note that cannot be settled.

    ``accept`` runs the note's choice (the only one, or ``choice_id``), with
    ``params`` merged over the choice's own params (edit-then-accept). ``dismiss``
    leaves the note alone. A missing note, an already settled one, a note waiting
    on Approve/Reject, or an ambiguous accept returns ``changed=False`` and a plain
    message, with nothing written.
    """
    from app.ai import trust
    from app.ai.capabilities.contract import PermissionScope

    note = await db.scalar(
        select(JournalNote).where(JournalNote.id == note_id, JournalNote.user_id == user_id)
    )
    if note is None:
        return SettleOutcome("There is no journal note with that id.")
    await _derive_state(db, note)
    if note.state != NOTE_STATE_NEEDS_OK:
        word = _STATE_WORDS.get(note.state, "already settled")
        return SettleOutcome(f"That note is {word}. Nothing changed.")
    if note.pending_action_id is not None:
        return SettleOutcome(
            "That note is waiting for Approve or Reject on the card. Nothing changed."
        )
    before = _snapshot(note)

    if action == "dismiss":
        note.state = NOTE_STATE_DECLINED
        note.choices = []
        await db.flush()
        await db.refresh(note)
        write_effect(EffectResource.journal)
        return SettleOutcome(
            "Left that note alone.",
            changed=True,
            note=_response(note, await _live_label(db, user_id, note)),
            undo_params={"note_id": note.id, "snapshot": before, "inner_undo": None},
        )

    raw_choices = [c for c in (note.choices or [])]
    if choice_id is not None:
        raw = next((c for c in raw_choices if c.get("id") == choice_id), None)
        if raw is None:
            return SettleOutcome("That note has no such choice. Nothing changed.")
    elif len(raw_choices) == 1:
        raw = raw_choices[0]
    elif not raw_choices:
        return SettleOutcome("That note has nothing to accept. Nothing changed.")
    else:
        options = ", ".join(f"{c.get('id')} ({c.get('label')})" for c in raw_choices)
        return SettleOutcome(
            f"That note has several choices: {options}. Which one? Nothing changed."
        )
    choice = JournalNoteChoice.model_validate(raw)

    if choice.capability is None:
        note.state = NOTE_STATE_DECLINED
        note.chosen_choice_id = choice.id
        note.choices = []
        await db.flush()
        await db.refresh(note)
        write_effect(EffectResource.journal)
        return SettleOutcome(
            "Left that note alone.",
            changed=True,
            note=_response(note, await _live_label(db, user_id, note)),
            undo_params={"note_id": note.id, "snapshot": before, "inner_undo": None},
        )

    capability = registry.get(choice.capability)
    if capability is None:
        return SettleOutcome("That choice is no longer available. Nothing changed.")
    if capability.permission_scope is PermissionScope.destructive:
        return SettleOutcome("That one needs your Approve on the card. Nothing changed.")
    try:
        parsed = capability.input_schema.model_validate({**choice.params, **(params or {})})
    except ValueError:
        return SettleOutcome("Those changes don't fit this note. Nothing changed.")
    thread = await get_or_create_journal_thread(db, user_id, note.entry_date)
    try:
        result = await trust.run_capability(
            db,
            user_id=user_id,
            conversation_id=thread.id,
            capability=capability,
            params=parsed,
        )
    except LookupError as exc:
        return SettleOutcome(f"{exc or 'That record no longer exists'}. Nothing changed.")
    note.chosen_choice_id = choice.id
    note.choices = []
    note.state = (
        NOTE_STATE_DONE
        if capability.permission_scope is PermissionScope.write
        else NOTE_STATE_RESOLVED
    )
    ref_type, ref_id = ref_from_output(choice.capability, result.output)
    if ref_type is not None:
        note.ref_type, note.ref_id = ref_type, ref_id
    await db.flush()
    await db.refresh(note)
    write_effect(EffectResource.journal)
    inner = (
        {"capability": result.undo.capability, "params": result.undo.params}
        if result.undo is not None
        else None
    )
    return SettleOutcome(
        "Done.",
        changed=True,
        note=_response(note, await _live_label(db, user_id, note)),
        undo_params={"note_id": note.id, "snapshot": before, "inner_undo": inner},
    )


async def restore(
    db: AsyncSession,
    user_id: str,
    note_id: str,
    snapshot: dict[str, Any],
    inner_undo: dict[str, Any] | None,
    registry,
) -> bool:
    """Put a settled note back as it was and undo the write the settle made."""
    from app.ai import trust

    note = await db.scalar(
        select(JournalNote).where(JournalNote.id == note_id, JournalNote.user_id == user_id)
    )
    if note is None:
        return False
    if inner_undo is not None:
        undo_cap = registry.get(inner_undo["capability"])
        if undo_cap is not None:
            thread = await get_or_create_journal_thread(db, user_id, note.entry_date)
            await trust.run_capability(
                db,
                user_id=user_id,
                conversation_id=thread.id,
                capability=undo_cap,
                params=undo_cap.input_schema.model_validate(inner_undo["params"]),
            )
    note.state = snapshot["state"]
    note.choices = snapshot["choices"]
    note.chosen_choice_id = snapshot["chosen_choice_id"]
    note.pending_action_id = snapshot["pending_action_id"]
    note.assistant_action_id = snapshot["assistant_action_id"]
    note.ref_type = snapshot["ref_type"]
    note.ref_id = snapshot["ref_id"]
    await db.flush()
    write_effect(EffectResource.journal)
    return True
