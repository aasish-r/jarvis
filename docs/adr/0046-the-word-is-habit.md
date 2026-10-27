# The screen word is "Habit"; the model stays a view

## Context

ADR-0044 shipped goal-linked recurring tasks under the word **Commitments**
(decision 4c). The feature is right, but the word was wrong for the product: the
person doing the thing calls it a **habit**, and "commitment" read like a second
object the product was asking them to maintain. The creation flow also still
looked like task capture (priority, due date, "Add to Backlog"), which made a
habit feel like a task with a schedule bolted on.

This ADR records the vocabulary and presentation change only. It does **not**
reopen the model: a habit is still a derived view over an ordinary goal-linked
recurring task (ADR-0044), a quota is still a cadence (ADR-0045), and no table,
status or column is added.

## Decision

### 1. The user-facing word is Habit

Every surface says habit: the Goals card section and its empty state, the add
affordance ("+ Add habit"), the Progress day-detail section, the Assistant's
`goals.list` copy, and the glossary. **Internal identifiers keep the old word**
(`commitments` payload field, `GoalCommitment`, `list_goal_commitments`,
`cadence_kind`) because renaming a stable wire field buys no user value and
would churn every reader; the mapping is recorded here and in `GLOSSARY.md`.
A future break-the-wire rename can be its own decision.

### 2. Every goal-linked recurring task shows under its goal

The read already includes a series regardless of where it was created: a repeat
created from the Tasks page with a `goal_id` has always been a habit. The card
now shows **all** of them — the 3-row cap and the "Show N more" expander are
removed — so "under the goal" is the whole truth instead of the first three.
A regression test pins that REST-created series (dated and quota) appear on the
goals payload.

### 3. Adding a habit is habit-shaped, on the same engine

The existing quick-add modal gains a `habit` presentation; the parsing, repeat
editor, similarity guard and create route are unchanged:

- Title "New habit", CTA "Create habit", fixed goal line (the card it came from).
- **Repeat armed by default** as a quota of 3 times a week — the habit-shaped
  cadence — and editable through the existing one repeat control.
- Task-only controls are not shown in this mode: priority, estimate, effort,
  due date, scheduled date/time, life area, goal picker, and the
  "Add to Backlog" / "Add & Schedule" CTAs.
- If the user removes the repeat, the sheet says plainly that a **one-off task,
  not a habit**, will be created and the CTA becomes "Create one-off task" — the
  action stays possible because the task engine is still the right tool, but the
  product no longer pretends it is a habit.

Reuse rather than a second form is deliberate: one engine, one validation path,
one create union. Only the presentation differs.

### 4. Natural-language recurrence stays a first-class path

The task parser already returns the repeat shape for "read 10 pages every day"
and "work out 3 times a week"; the habit sheet keeps the parsed rule when the
sentence carries one and keeps the armed default when it does not. Consolidating
the separate AI parsers onto the Assistant tool loop is investigated separately
(#285) and is not part of this change.

## Consequences

- Docs/glossary/ADRs use **Habit** for the user-facing concept; code and the
  wire field use `commitments`. Anyone reading both should treat them as the
  same derived read.
- The Goals card grows with a goal's habit count (no cap). That is intentional:
  a goal with five habits shows five; the card is a summary, not a teaser.
- Existing APIs, migration and Android behavior are untouched. Android still
  cannot show or log a quota (no task row) until #279.
- The Assistant's copy (goal list, delete preview) now says habit, so the model
  hears the same word the user sees.
