# Notes are items, comments are annotations

## Context

[ADR-0052](0052-capture-items-as-tasks-not-a-plan-note.md) (2026-10-29) fixed a
real failure: a career-planning Conversation was saved as one prose Note listing
the user's buckets and ideas, so nothing could be scheduled or completed. Its
fix was a blunt absolute — *every idea or option becomes its own task; never put
a list of ideas in a note*. That over-corrected. Many things a user says in a
Conversation are things they are **considering**, not commitments they have
made: "I'm thinking about growing medicinal plants", "maybe a weekly
newsletter", "this course looks interesting". Turning each of those into a Task
fills the backlog with things the user never agreed to do, and gives them no
place to record what they later learn about the idea.

Two relevant capabilities were also missing. Notes could be created and searched
but not **annotated**: "I tried the pottery class and loved it", "here's a photo
of the studio" had nowhere to go except editing the note body. And the Assistant
could not see or add a comment even though the product already renders a
comment thread on tasks (`backend/app/domains/comments/`).

The note model already had the right shape: [ADR-0027](0027-notes-subsume-ideas-state-in-tags.md)
subsumed the rejected `ideas` domain into Notes, exactly one home per Note
(a Note List), and free-form Tags — with state expressed as tags by convention,
not a typed status field.

## Decision

**A three-level capture funnel, mirroring how a person actually uses a
notebook:**

1. **Note List → Note (candidate item).** A candidate, option or idea the user
   is considering is saved as its **own Note** in the Note List that fits —
   one `notes.add` per item, never one prose Note that lists several. The
   Assistant searches notes and lists first (`notes.search`), reuses an existing
   list, creates one only when none fits, and says what it saved. This happens
   **unprompted**: the user does not have to say "save this".
2. **Comment (annotation).** Thoughts, things to try, photos and progress about
   a named Note are added as a **Comment** on that Note. The model finds the
   Note with `notes.search` first; the comment write is visible but *not core*,
   so the prompt describes the gesture ("comment on that note") and the tool is
   discovered through `assistant__search_tools` (ADR-0043). Task comments keep
   working unchanged: a Comment has exactly one parent, a task or a note.
3. **Task (commitment).** Only a commitment — something the user has decided to
   do — becomes a Task, one task per commitment, linked to the goal it serves
   when one fits. A discussion that **weighs several candidates** produces
   **one decision task** (undated, linked to the goal it serves), created
   unprompted, never one task per candidate.

**State is a per-Note Tag in the user's own vocabulary.** "Explored",
"dropped", "considering", "tried" — whatever wording the user uses — are tags.
The Assistant reuses an existing tag spelling through the tag vocabulary
(`notes.tag`, populated from the real Notes), never invents a reserved
namespace (`state:`), and **never deletes a Note to mark it dropped**: dropping
is a state, not a deletion. This is ADR-0027's convention, now stated as capture
policy rather than left implicit.

**No new noun, no mode, no second surface.** The funnel rides on the primitives
that already exist (Note Lists, Notes, Tags, Tasks, the comment thread). The
Assistant gains only the read/write it was missing on the annotation level.

## Rejected alternatives

- **Tasks for every idea (ADR-0052's absolute).** The original failure was one
  prose note, not notes as a concept. An idea the user is considering is not a
  commitment; filing it as a task creates work the user never accepted and
  loses the place to record what they learn about it. ADR-0052 is superseded for
  capture semantics; its "never one prose plan note" and "commitments are
  tasks" lessons survive in this ADR.
- **A done/crossed-off status on Notes.** That is a Task's lifecycle, and it
  would leave two trackable nouns with overlapping state. The user's own tags
  already carry "explored"/"dropped" without a schema decision; the board's
  CROSSED OFF zone stays a view over tasks.
- **A parallel `ideas` domain.** [ADR-0027](0027-notes-subsume-ideas-state-in-tags.md)
  already deleted one; recreating it would duplicate the note shape and force a
  second domain for reading items.
- **Per-note hero images / a photo field on Note.** Photos about an item are an
  annotation on the conversation about it, not the item's identity, and the
  comments domain already has the direct-to-GCS attachment flow. A second image
  pipeline on Note would be a parallel surface for the same bytes.
- **Editing the note body to record progress.** It rewrites the item the user
  saved and loses ordering/attribution; a Comment is append-only and carries
  photos.

## Consequences

- **Two new visible Capabilities plus one hidden undo** (ADR-0042 addendum #8):
  `notes.comments` (read, visible, non-core), `notes.comment` (write, visible,
  non-core, applies immediately, undoable) and the hidden
  `notes.delete_comment` (write, undo-only). Measured 2026-10-30: the visible
  tool surface moves 69,596 → 71,198 chars / 86 → 88 tools (+1,602), 6.4% below
  the pre-hardening surface; `BUDGET_CHARS` moves to 71,550 and the floor is
  restated as at least 5.9% below.
- **The comments domain becomes Covered, not Exempt.** Its Assistant namespace
  is its parent's (`notes.comment` / `notes.comments`), the cross-namespace read
  precedent established by the reflection stores; `coverage.py` names the read
  explicitly and the same validation applies.
- **Capture is a model-facing prose policy, pinned by tests.**
  `backend/tests/test_assistant_capture_policy.py` fails if any of the four
  rules (candidate → one note each, weighing → one decision task, annotation →
  comment on the note, state → user-vocabulary tag) disappears from
  `ASSISTANT_SYSTEM_PROMPT`, or if the old "ideas are tasks" absolutes return.
  `backend/tests/test_capabilities_notes_comments.py` pins the read/write/undo
  wiring and ownership.
- **One new domain contract.** The comments service now attaches a comment to
  exactly one parent (task or note) and notes carry a `comment_count`; the
  parallel backend/frontend slices consume those. This ADR owns only the
  Assistant side.
- **Prompt coherence holds.** The prompt names only core tools
  (`notes__add`, `notes__search`, `tasks__create`, `learnings__create`); the
  comment gesture is described, not named, because the comment tool is
  discoverable rather than always loaded.
