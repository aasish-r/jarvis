# Recurring Slots + Witness-First Momentum — Design

> Date: 2026-09-16
> Status: approved for implementation
> Mockup: `docs/product/mockups/2026-09-16-recurring-slots-momentum-mockup.html`
> Research: `docs/product/research/2026-09-16-gamification-patterns.md`
> Scope: recurring calendar slots, slot completion, witness-first progress, chat-driven planning/focus, day-calendar Pane.

## 1. Product intent

The planner today can schedule one-off slots. This adds three capabilities that together make the planner the surface the user returns to:

1. **Recurring slots** — a slot can repeat on a cadence, the way a Google Calendar meeting does, with per-occurrence exceptions.
2. **Completion as a satisfying moment** — marking a slot done fills it with warm gold and Jarvis witnesses it in one line. No points, no streaks, no punishment (research note §2).
3. **Planning and focus by chat** — the Assistant can create slots, start focus, and end focus; when it shows the day it renders only the day grid in the right Pane.

Success criteria: the user can create a weekday-morning writing slot in one interaction, mark today's occurrence done in one tap, see "showed up 5 of 7 days" on Progress, and start/stop a focus session entirely from the conversation.

## 2. Locked decisions

| Decision | Choice |
|---|---|
| Gamification | Witness-first momentum. No XP, levels, currency, flames, or visible streak. Momentum appears on the Progress page only. |
| Recurrence model | Series + per-occurrence exceptions. Scopes: `this` / `following` / `all`. |
| Repeat patterns | Daily (every N days), Weekly by weekday (every N weeks), Monthly by date, Weekday preset (weekly M–F). Optional end (`until` date or `count`). |
| Pane drag | The "DnD is Workspace-only" rule is **dropped**. Panes may mount their own lightweight `DndContext`; the day calendar Pane supports move/resize. |
| Focus from chat | "Start focus" always starts an ad-hoc open-ended session. "End focus" finishes it and offers the existing check-in. |
| Momentum surface | Progress page only. Planners and Today show no aggregate. |
| Completion gesture | Tap the block's check circle. No forced ratings on quick completion; the focus check-in remains for focus sessions. |

**Also supersedes** the `CONTEXT.md` / chat-first spec line that a Pane shows no drag affordances. Recorded as a design-system amendment in §10.

## 3. Data model

### 3.1 New table `slot_series`

| Column | Type | Notes |
|---|---|---|
| `id` | String(36) PK | |
| `user_id` | FK users | |
| `title` | String(255) | resolved at series creation |
| `block_type` | String(50) | task/focus/break/personal/meeting |
| `life_area` | String(20) | work/personal |
| `effort_category` | String(50) null | |
| `notes` | Text null | |
| `goal_id` | FK goals null, SET NULL | |
| `source` | String(50) | default `manual` |
| `freq` | String(20) | `daily` \| `weekly` \| `monthly` |
| `interval` | Integer | default 1, 1–52 |
| `dow_mask` | String(7) null | weekly only, `MTWTFSS`, `-` = off |
| `month_day` | Integer null | monthly only, 1–31 (skip months without it) |
| `start_date` | Date | first occurrence |
| `end_date` | Date null | inclusive; null = open-ended |
| `start_time` | Time | local time-of-day |
| `duration_minutes` | Integer | |
| `materialized_through` | Date null | materialization watermark |
| `created_at` / `updated_at` | DateTime | |

Indexes: `ix_slot_series_user_start` (`user_id`, `start_date`).

**Recurring slots do not attach tasks in v1** (non-goal §8): a linked task carries one `scheduled_date`, which cannot mirror to every occurrence. The recurrence controls are hidden when task links are present, and vice versa.

### 3.2 `time_blocks` changes

- Add `series_id` String(36) null FK `slot_series.id` `ondelete=SET NULL`, indexed.
- Add partial unique index `uq_time_blocks_series_start` on (`series_id`, `starts_at`) where `series_id IS NOT NULL` — makes materialization idempotent.

`series_id` is the only link. Occurrences are ordinary `time_blocks` rows with their own status, feedback, and notifications.

### 3.3 Materialization

`ensure_series_materialized(db, user_id, through: date) -> int` materializes every active series occurrence in `(materialized_through, through]`, capped at 366 days per call, and advances the watermark. Occurrence dates are computed from the rule; for each, insert a `time_blocks` row copied from the series with `starts_at`/`ends_at` resolved from the user's timezone. The partial unique index makes double-inserts impossible.

Reads materialize through `max(requested_day, today + 2)` so the next day's reminders exist. No cron is added in v1 (non-goal §8).

### 3.4 Migration

New Alembic revision `2026_09_16_slot_series`, `down_revision = "2026_09_13_merge_assistant_heads"`, SQLite-friendly `batch_alter_table`. Also add `import app.domains.planner.models` to `backend/alembic/env.py`.

## 4. Recurrence semantics

| Scope | Behaviour |
|---|---|
| `this` | Edit/delete only this occurrence. The occurrence is detached (`series_id = NULL`) and edited as a standalone slot. |
| `following` | End the old series the day before this occurrence; create a new series starting at this occurrence with the changed fields; delete future `planned` occurrences of the old series and materialize the new one. |
| `all` | Update the series; apply metadata to future `planned` occurrences; if the timing rule changed, delete future `planned` occurrences and re-materialize. |

**Rule change vs metadata change.** Queue/time changes (`freq`, `interval`, `dow_mask`, `month_day`, `start_time`, `duration_minutes`) re-materialize future occurrences. Metadata changes (title, block_type, life_area, effort_category, notes, goal_id) are written in place to future `planned` occurrences. Past `done`/`missed` occurrences are never rewritten.

**Deleting a series** hard-deletes future `planned` occurrences (cancelling their reminders) and nulls `series_id` on past ones.

**Detaching** (`clear_recurrence=true` on a single occurrence) nulls `series_id` and leaves the slot as a one-off.

## 5. Completion

New write capability `planner.complete_slot` and REST `POST /api/planner/slots/{id}/complete`.

- Only transitions a `planned` slot to `done` (in-progress focus uses `planner.finish_focus`). Idempotent-safe: a non-planned slot returns 409 with a clear message.
- No ratings required. Returns:

```json
{
  "slot": TimeBlockOut,
  "summary": "Done — that counts.",
  "done_today": 2,
  "planned_today": 3,
  "milestone": null
}
```

- `summary` prefers "That's {done} of {planned} today." when work remains, otherwise "Done — that counts.".
- `milestone` fires once at the 10th and 25th completion of a series: "That's 10 times you've shown up for this." Never revoked, never repeated.
- Undo: hidden `planner.restore_session` inverse (restores status to `planned`) — already exists.

Absence stays quiet: a `missed` slot is a dashed outline, never red/amber. No penalty, no counter.

## 6. Momentum (Progress page only)

`GET /api/planner/momentum?date=YYYY-MM-DD`:

```json
{
  "date": "2026-09-21",
  "window_days": 7,
  "days_shown_up": 5,
  "days": [{"date": "2026-09-15", "showed_up": true}],
  "series_effort": [
    {"series_id": "…", "title": "Morning writing", "cadence": "Mon, Wed, Fri", "done": 3, "planned": 4}
  ],
  "quiet_week": false
}
```

- `days_shown_up` counts the trailing 7 days that contain at least one `done` slot. `quiet_week` is true when `days_shown_up <= 2`.
- `series_effort` is per series for the calendar week containing `date`: `planned` = occurrences in `planned|done|missed` (cancelled excluded).
- The Progress page renders a "Showing up" card: the 7 day dots, then per-series gold bars with cadence labels, then (when quiet) the Fraunces line "Quiet week — that's allowed too."
- No streak number, no reset, no red days. Momentum only ever decays a rolling count.

## 7. Chat-driven planning and focus

### 7.1 New / extended capabilities

| Capability | Scope | Input | Behaviour / views |
|---|---|---|---|
| `planner.show_day` | read | `{date?}` | Returns `planner.dayCalendar` for the date (defaults today). |
| `planner.complete_slot` | write | `{block_id}` | Completes a slot; returns `planner.dayCalendar`. |
| `planner.start_focus` | write | `{}` | Ad-hoc open-ended focus session; returns `planner.dayCalendar` + running block. Hidden `planner.undo_focus_start` inverse. |
| `planner.finish_focus` | write | `{block_id?}` | Finishes the running focus session; returns `planner.sessionResolution` check-in. Hidden restore inverse. |
| `planner.create_slot` | write | + `recurrence?` | Now also returns `planner.dayCalendar` for the affected day. |
| `planner.update_slot` | write | + `recurrence?`, `scope?`, `clear_recurrence?` | Returns `planner.dayCalendar` for the affected day. |
| `planner.delete_slot` | destructive | + `scope?` | Existing behaviour + recurrence scope. |

Routing: `focus` is already in the planner namespace; add `focusing`, `start`, `end`, `repeat`, `recurring`, `every`, `weekdays` synonyms.

### 7.2 New View Component `planner.dayCalendar`

- Form `pane`; payload `{date: string}`.
- Actions: `complete` → `planner.complete_slot`, `update_slot` → `planner.update_slot`, `delete_slot` → `planner.delete_slot`, `create_slot` → `planner.create_slot`.
- Renders **only** the day grid: hours gutter, now line, blocks. No Task rail, no Reasoning rail. Drag to move, edge-drag to resize (its own `DndContext`), tap the check circle to complete, tap a block for a compact popover.
- A running focus session shows a `Focusing mm:ss · End` pill in the pane header.
- Registered in both `backend/app/ai/capabilities/views.py` and `frontend/src/viewComponents/index.ts`.

### 7.3 Focus from chat

- "start focus" → `planner.start_focus` always starts an ad-hoc session (the existing `start_focus_session` behaviour), even if a planned focus slot exists.
- "end focus" → `planner.finish_focus` sets `ends_at`/`done` and opens the existing check-in pane.
- Both are normal trust-spine writes with undo, so the conversation shows a quiet action line.

## 8. Non-goals

- Recurring slots with attached tasks (see §3.1).
- RRULE/`EXDATE` iCalendar strings; we store the rule structurally.
- Editing a series rule from the chat beyond create/convert/single-occurrence.
- Background cron materialization (reads materialize lazily).
- Points, levels, badges, currency, or any loss-framed reward.
- Changes to Today or Weekly surfaces.

## 9. Validation and errors

- `freq=weekly` requires at least one weekday; `freq=monthly` requires `month_day` 1–31; `interval` 1–52; `end_date >= start_date`; `count >= 1`.
- `scope` on a non-series slot is ignored (treated as `this`). `scope=following`/`all` on a non-series slot is a 409 with a clear message.
- Completing a non-`planned` slot is 409. Finishing focus with none running is 409.
- Recurrence edits never touch a past `done`/`missed` occurrence.

## 10. Design-system amendment

`docs/product/specs/2026-04-29-ui-design-system.md` §2.6 says "No bounces, no springs, no micro-interactions on hover that imply gamification", and the chat-first spec says a Pane shows no drag affordances. This feature keeps the motion rule — completion is a single 120ms ease-out gold fill — and **relaxes only the Pane-drag rule**. Update `CONTEXT.md`'s Side Panel section to remove the "Pane shows no drag affordances" implication during implementation.

## 11. Acceptance criteria

1. Creating a slot with Repeat set to Weekly / Mon+Wed+Fri / until a date produces three series occurrences visible on the relevant days, each with a `↻ Mon, Wed, Fri` chip.
2. Editing one occurrence with scope `This slot` leaves the other occurrences unchanged; `All slots` changes the rule everywhere future.
3. Tapping a block's check circle marks it done, fills it gold, and produces the witness summary with correct `done_today`/`planned_today`.
4. A missed occurrence renders as a quiet dashed outline; no red, no penalty, no counter.
5. Progress shows "showed up N of 7 days" and per-series effort bars; a sparse week shows the quiet-week line.
6. Typing "show me today" in chat renders only the day grid in the right Pane, with no Task/Reasoning rails.
7. Drag and resize work inside that Pane.
8. "start focus" from chat starts a session and shows it running; "end focus" finishes it and opens the check-in.
9. All writes are scoped by `user_id`, go through the trust spine, and offer undo.
