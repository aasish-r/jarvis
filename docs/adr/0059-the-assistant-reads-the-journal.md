# The Assistant reads the journal

Supersedes the journal-action parts of [ADR-0040](0040-journal-extraction-single-source.md) and
[ADR-0051](0051-one-task-creation-path.md) (#549). The typed extraction pipeline stays for fitness
capture only.

## Context

A journal entry is read by the typed extraction pipeline (`extraction_pipeline.py`): one triage
call and one extraction call, then a confidence-gated materializer that writes some items, stages
the rest as bell `Suggestion`s, and records an `ExtractionReceipt` for "Jarvis added N items ·
Undo". The Conversation reads the same words differently: it calls typed Capabilities through the
trust spine ([ADR-0026](0026-destructive-actions-are-confirmed-not-gated.md)), where a write
applies at once with an undo and a destructive write waits for approval.

Two readers of the owner's words means two policies for one gesture. The journal path has its own
item types, its own duplicate handling, its own confidence threshold and its own undo ledger; it
cannot use a Capability the Conversation gains, and its uncertain items land in the bell, away
from the line that caused them. The coach's daily digest sits beside the entry as a separate card
with Done/Dropped buttons, so the journal page has three surfaces (entry, digest, receipt line)
for what is one act of writing.

## Decision

1. **One brain.** After a writing pause, the entry's new or changed lines (the existing delta and
   debounce machinery) go to the Assistant as one silent turn. The turn runs in a **hidden journal
   thread**: a `Conversation` row with `status = "journal"` and `journal_day` set, one per user per
   day (`uq_conversations_journal_day`). It is never `active`, so it can never become the user's
   Conversation and `uq_conversations_active_user` is unchanged. The turn uses the Conversation's
   Capabilities, discovery and trust spine. The interface is
   `app.ai.journal_reader.read_entry(db, user_id, entry, targets, *, past_day)`.
2. **One journal-only rule.** Act only on what the entry states as done or decided. Wishes and
   venting change nothing. An unclear item, or a write the trust spine marks destructive, becomes a
   **Journal note** in the `needs_ok` state with one-tap choices or Approve/Reject; it applies
   nothing until the owner taps or later writing settles it. On a past day's entry nothing applies:
   every change is a `needs_ok` note.
3. **The Journal margin replaces receipts and journal bell suggestions.** Every thing Jarvis takes
   from an entry is a `journal_notes` row (state `done | needs_ok | undone | resolved | declined`)
   anchored to its exact source line. Undo and approve/reject reuse the Conversation's
   `/api/conversation/actions/{id}/undo` and `/pending-actions/{id}/approve|reject`; there is no
   second undo ledger. Journal reads stage no bell `Suggestion` and write no new
   `ExtractionReceipt`; existing receipts stay readable and undoable as history.
4. **Journal prompts reuse the digest rows.** `coaching_digest_items` gains `source`
   (`coach | journal`) and the statuses `accepted` (tapped into the entry) and `retired` (a later
   read found it answered). A tapped prompt is written into the entry as a plain-text
   **"Jarvis asked"** line (`journal/asked_lines.py`, mirrored by `lib/journalAskedLines.ts`); the
   reader and the reflections treat that line as Jarvis's question, never the owner's words. The
   Android Done/Dropped answer path is unchanged.
5. **The extraction pipeline narrows to fitness capture.** `extraction_pipeline.py`, its typed
   items and the materializer stay for fitness capture. ADR-0040's backlog and per-entry lock stay,
   but the backlog now calls the reader; ADR-0051's "the extraction materializer (Journal live
   extraction...)" caller and ADR-0040's journal bell staging are superseded.
6. **Calm.** Nothing posts into the Conversation from the journal. Notes and prompts change only
   after a read, without animation. Discuss on a note opens an ordinary Conversation turn that
   names the action and its line.

## Rejected alternatives

- **Keep the extraction pipeline and move its output into the margin.** It would keep a second
  set of item types, a second duplicate policy and a second undo ledger, and every new Capability
  would need a matching extraction type to be reachable from the journal.
- **Run journal turns in the active Conversation.** The transcript would fill with turns the owner
  never typed, and the active Conversation's context would carry the whole journal.
- **A new prompts table.** A prompt is the digest's question with a different home; a second table
  would split carry-over and the Android answer path.
- **Markup for asked lines.** The entry is plain text everywhere (export, Android, search); a
  readable prefix survives all of them, hidden ids or HTML do not.

## Consequences

- `journal_reader.read_entry` is the one way a journal entry changes records. Tests drive it with a
  scripted fake model against a real database.
- The bell no longer receives journal-read suggestions; uncertain journal items live beside their
  line until answered.
- The daily digest card leaves the journal page; its rows are the page's prompts.
- Hidden journal threads accumulate one per day of writing. They are audit trail, not user
  content, and are never listed.

## Status

Accepted (2026-11-28).
