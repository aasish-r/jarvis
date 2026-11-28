"""The journal reader: the Assistant reads an entry's new lines (#549, ADR-0059).

Interface only (T1). T2 implements ``read_entry``; T3's journal service calls it
from the debounced read job, the nightly sweep and the backlog; tests outside
T2 mock it at this interface.

Contract for the implementation:

- **One silent Assistant turn per call**, in the entry's hidden journal thread
  (``Conversation`` with ``status="journal"`` and ``journal_day=entry.date``;
  created on first read). Same Capabilities, discovery and trust spine as
  ``assistant.stream_turn``: a write applies at once and records an
  ``AssistantAction``; a destructive Capability is staged as a ``PendingAction``.
  Nothing is appended to, or read from, the user's active Conversation (AC12).
- **Inputs.** The full entry text is context; ``targets`` (from
  ``journal.diff.compute_extraction_targets``) are the only lines the turn may
  act on. "Jarvis asked" lines (``journal.asked_lines``) are Jarvis's own
  questions, never targets. The open ``needs_ok`` notes and the day's
  ``pending`` prompts are context too, so later writing can settle or answer
  them.
- **The journal rule.** Act only on what the lines state as done or decided.
  Wishes and venting change nothing and leave no note. An unclear item becomes
  a ``needs_ok`` note with one-tap ``choices``; a staged destructive write
  becomes a ``needs_ok`` note with ``pending_action_id``. A reflective thread
  becomes a ``journal``-source prompt (``coaching_digest_items``). Every note
  records the exact ``source_line``. Never stage a bell ``Suggestion``.
- **Later reads.** Settle a ``needs_ok`` note that new text answers (apply it;
  the note becomes ``done``), retire ``pending`` prompts the new text answers,
  and correct a ``done`` note's action when its source line was edited.
  Deleting a line undoes nothing.
- **Past days.** ``past_day=True`` applies nothing: every change is a
  ``needs_ok`` note (a write becomes a note with a single "Do it" choice).
- **No targets, no call.** An empty ``targets`` list returns
  ``JournalReadResult(made_call=False)`` without touching the model (AC13).

The caller owns the transaction boundary and the per-entry lock; the reader
flushes but does not commit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.ai.capabilities import CapabilityRegistry
    from app.ai.llm import LLMClient
    from app.core.models import InputSource


@dataclass(frozen=True)
class JournalReadResult:
    """What one read changed, by id. The journal service logs it; tests assert it.

    Every list holds row ids written or moved by *this* read only:

    - ``conversation_id``: the hidden journal thread the turn ran in (``None``
      when no call was made).
    - ``made_call``: whether the model was called at all.
    - ``applied_action_ids``: ``AssistantAction`` ids applied (new or settling).
    - ``staged_pending_action_ids``: ``PendingAction`` ids the trust spine staged.
    - ``notes_created``: new ``JournalNote`` ids (``done`` or ``needs_ok``).
    - ``notes_settled``: ``needs_ok`` notes this read moved to ``done`` /
      ``resolved`` from the owner's later writing (AC7).
    - ``notes_corrected``: ``done`` notes whose action was corrected after the
      source line was edited (AC11).
    - ``prompts_added``: new ``journal``-source ``coaching_digest_items`` ids.
    - ``prompts_retired``: prompt ids moved to ``retired`` because the writing
      answered them (AC10).
    """

    made_call: bool = False
    conversation_id: str | None = None
    applied_action_ids: list[str] = field(default_factory=list)
    staged_pending_action_ids: list[str] = field(default_factory=list)
    notes_created: list[str] = field(default_factory=list)
    notes_settled: list[str] = field(default_factory=list)
    notes_corrected: list[str] = field(default_factory=list)
    prompts_added: list[str] = field(default_factory=list)
    prompts_retired: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        """True when the read wrote or moved anything the page shows."""
        return any(
            (
                self.applied_action_ids,
                self.staged_pending_action_ids,
                self.notes_created,
                self.notes_settled,
                self.notes_corrected,
                self.prompts_added,
                self.prompts_retired,
            )
        )


async def read_entry(
    db: AsyncSession,
    user_id: str,
    entry: InputSource,
    targets: list[str],
    *,
    past_day: bool,
    llm: LLMClient | None = None,
    registry: CapabilityRegistry | None = None,
) -> JournalReadResult:
    """Read ``targets`` of ``entry`` as one silent Assistant turn.

    ``entry`` is the journal ``InputSource`` (its ``date`` is the entry day and
    its ``content`` the full text). ``llm`` and ``registry`` default to the
    Conversation's (``assistant.get_assistant_llm``, ``build_default_registry``);
    tests pass a scripted fake. Implemented by T2.
    """
    raise NotImplementedError("journal_reader.read_entry lands in #549 T2")


__all__ = ["JournalReadResult", "read_entry"]
