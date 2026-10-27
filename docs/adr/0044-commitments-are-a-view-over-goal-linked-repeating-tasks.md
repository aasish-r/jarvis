# Commitments are a view over goal-linked repeating tasks

> **Vocabulary update:** the user-facing word is now **Habit** (ADR-0046). The
> model, counting contract and rejected alternatives below are unchanged; the
> internal field/identifier names still say `commitment`.

## Context

Goals could show a target, a deadline, progress notes and a weekly effort count, but not the thing
the user actually wants from a goal: **did I do the thing I said I'd do this week?** A habit — read
daily, run three times a week — is the missing evidence layer under a goal. The obvious design is a
new `Habit` object with its own table, streak and completion log; that would add a noun, a page, a
duplicate scheduler and a second source of truth for "what did I do on Tuesday".

The tasks domain already has the machinery: a recurring task is a repeat rule plus one ordinary
**occurrence** per scheduled day (ADR-0037), a Missed day closes quietly after two days (ADR-0038),
and a task may carry a `goal_id`. So a habit under a goal is already representable — the only thing
missing is a read that answers "for this goal, what is planned this week, what is done, what is
left?", and surfaces for it.

This ADR records the model chosen after the design discussion (`.scratch/goal-habits`, throwaway):
**1a** one model — reuse repeating tasks, no habit object; **2a** fixed-day cadence in v1; **3a** the
Goals list card plus the Progress day detail, no goal-detail page; **4c** the word on screen is
**Commitments**.

## Decision

### 1. A Commitment is a *view*, not a noun

A commitment is a **goal-linked recurring task**, presented as that goal's commitment. There is no
commitment table, column, status or counter, no completion log, and no migration.
`GLOSSARY.md` records the word and the "avoid habit/streak/quota/tracker" variants.

The single read is `app.domains.goals.aggregation.list_goal_commitments`; the Goals card and the
Progress day detail both render it, so the two surfaces cannot disagree.

### 2. The counting contract is fixed

- **One week, Monday-anchored in the user's timezone** (`core.time.week_span`); callers pass
  `week_start`, `week_end` and the local `today`, never a server date.
- **The past comes from occurrence rows**, bucketed by `scheduled_date`: a late tick inside the
  two-day grace still scores its planned day.
- **The future comes from the repeat rule** and never creates a row (ADR-0037).
- **A soft-deleted occurrence is not part of the plan**, including one dated today or later; it must
  never be re-derived from the rule.
- **Done / skipped / missed / open / planned / not_planned** stay distinct. A system Missed close is
  not a user skip (ADR-0038).
- `planned_this_week` is the whole plan; `left_this_week` is only what is still actionable (today and
  later), so a past Missed day never reads as "1 left".
- A **stopped** series keeps its history and gets no future expectation.
- **No percentages, streaks, scores or ratios.** The card speaks in days ("3 of 4 · 1 left"), because
  "75%" invites a game the product does not want to play and hides *which* day is left.

### 3. Surfaces: Goals card + Progress day detail only

- The **Goals** list gains a per-goal Commitments section: up to three rows, each with cadence, "N of
  M this week · left", and a seven-day trail whose state is carried by shape **and** title/aria, not
  colour alone. Ticking is the ordinary task tick, not a second control.
- **Progress** gains commitments in its **day detail** (what was planned/done that day, why a day was
  quiet). It deliberately gets **no panel above the calendar**: the calendar is the month's story, and
  a week-scoped panel above it would compete with that reading. (This reverses the mockup that had
  the panel — the shipped spec revision is authoritative.)
- There is **no goal-detail page**. A goal, like a task, is read through the list, the calendar and the
  Conversation; a dedicated page would be a second surface to keep in sync for one number.
- Read surfaces never offer a tick of their own; the tick is `tasks.complete` / toggling the ordinary
  occurrence, so trust, undo and reminders stay in one place.

### 4. Cadence is fixed-day in v1; "N times a week" is a cadence, not a quota

The Assistant and the Quick add sheet capture "three times a week" by turning it into fixed weekdays
(spread across the week) through the existing repeat rule, and say which days were chosen. A
**free-day quota** — "three times this week, any days" — needs a different model: no pre-created
occurrences, completion rows on demand, a `cadence: date_set | quota` discriminator, a `period` and
`target_count`, and a period snapshot on the task. That is a real feature with a real cost (effort L,
P0–P3, plus an Android parity gap) and it is **out of scope here**; it lives in #205. In particular
nothing in this feature may imply a quota: no "flexible" cadence label, no "3× this week" copy that
would survive a quota implementation half-done.

### 5. Goal delete keeps the habit, drops the label

Deleting a goal is a hard delete and SQLite does not enforce the repeating anchor's
`ON DELETE SET NULL` (`PRAGMA foreign_keys` is off). `delete_goal` therefore explicitly clears
`goal_id` on the goal's repeating tasks and occurrences, emits **both** the `goals` and `tasks`
Effects, and the destructive Capability's preview names the count: "Its 2 commitments will keep
repeating as ordinary tasks." The user's history and habit survive; the commitment surface disappears
with the goal; the rows never dangle.

### 6. Effects make the surfaces one answer

A task write can be a commitment tick, so `tasks` invalidates the goal week and the Progress family;
a goal write invalidates both too. The Goals page reads through the shared `queryKeys.goals()` query
rather than a one-off effect, so the invalidation has a subscriber.

## Rejected alternatives

- **A `Habit`/commitment table.** Two schedulers, two completion logs, and a migration for data the
  task rows already hold. It also re-introduces the noun the glossary has avoided since ADR-0037.
- **A quota model in v1.** Biggest model change of the three, defers well, and the fixed-day version
  already answers the user's question. #205 keeps the analysis.
- **A Commitments panel above the Progress calendar.** Duplicates the Goals card on the page that owns
  the month view; the day detail is where a day's evidence belongs.
- **A goal-detail page.** A new screen for a number the list and the calendar already show.
- **Streaks / percentages / scores.** Motivating by shame or gamification; banned by the design
  language and rejected in the design discussion.
- **A dedicated tick control on the card or calendar.** The task tick already exists; two affordances
  for one action is the thing this product removes, not adds.

## Consequences

- Additive only: `GET /api/goals` carries `commitments` per goal and the calendar carries a
  `commitments` list for the requested month; no migration, no new noun, no Android change (the
  Android view-component fallback ignores additive JSON and the Assistant's prose still answers).
- The `goals.list` Capability payload now includes the week's commitments; the tool-surface budget
  (ADR-0042) is honoured by trimming the description elsewhere, not by dropping the field.
- Stopped series remain visible on the card (with their history); ordering/liveness polish and
  per-cycle "which days" wording are follow-ups, not model changes.
- The #205 quota model would extend the same read with a cadence discriminator and on-demand rows; the
  counting contract in §2 is written so the past branch (rows) survives that change untouched.
