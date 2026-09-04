# Session Lifecycle & Per-Session Feedback

**Date:** 2026-07-03
**Status:** Approved design — the keystone of the focus & reality initiative
**Scope:** Piece 2 of 5. Establishes the session lifecycle and feedback model that Pieces 3, 4, and 5 build on.

## Goal

Give a focus/task planner block a real lifecycle — `planned → done | missed | cancelled` — and a place to capture per-session reflection: focus quality, work done, and an optional free-text note that feeds the Planner agent's learnings. This is the data layer that makes nudges meaningful, trends observable, and the dashboard re-imagining possible.

## Decisions (locked during brainstorm)

| Decision | Choice | Why |
|---|---|---|
| What counts as a session | `focus` and `task` blocks | Matches how the mental dashboard already derives focus blocks today. |
| Lifecycle states | `planned → done \| missed \| cancelled` (option A) | The app nudges & pings; it is not a timer you babysit. "Is a session live?" is derived (`status == planned AND starts_at <= now < ends_at`), not a stored state. |
| Feedback shape | Two taps + optional free-text (option C) | Focus quality (1–5) AND work done (1–5) separate "dialed in but task was hard" from "drifted." Free-text feeds a Learning. |
| Where feedback lives | Separate `SessionFeedback` table (option A) | `TimeBlock` answers *did it happen?*; `SessionFeedback` answers *how did it go?* Outcome is required; reflection is optional. |

## Design Principle

> Feedback is optional; the outcome is not.

Every `focus`/`task` block that has passed its window must reach a terminal state (`done`/`missed`/`cancelled`). Whether the user leaves a `SessionFeedback` is up to them — the post-session ping (Piece 4) will offer it, but a silent "done" is valid.

This keeps trend data honest (every session has an outcome) without making reflection a chore.

## Non-Goals

- **No notifications, nudges, or pings in this spec.** Pieces 3 & 4. This spec only defines *where feedback lives and how it gets written* — not *what triggers the user to write it*.
- **No dashboard / trends UI.** Piece 5. This spec defines only the data the dashboard will read.
- **No "in progress" / running-timer state.** Deliberately out of scope. A future distraction-nudge feature (watching a live session for too many opens) derives "live" from the planned window — see the Live-session derivation note below.
- **No changes to how blocks are *created*.** This spec adds lifecycle and feedback to blocks that already exist via the planner's create/AI-proposal flows.
- **No changes to the reality overlay.** That is Piece 1, already specced.

## Data Model

### Extend `TimeBlock` — new statuses

`backend/app/domains/planner/models.py` — `TimeBlock.status` currently `Literal["planned", "cancelled"]`. Extend the CHECK constraint (or Pydantic literal) to:

```
status ∈ { planned, done, missed, cancelled }
```

(No `in_progress` — a live session is *derived*, not stored; see "Live-Session Derivation" below.)

- `planned` — default, the window has not yet been resolved.
- `done` — the user did the work. Set by the user (or a future nudge reply). No payload required.
- `missed` — the window passed with no action. Set by the user, or auto-set by a sweep job (see below).
- `cancelled` — existing behaviour (soft-cancel via `DELETE /planner/slots/{id}`).

A migration adds the new allowed values to the status check. Existing rows are all `planned`/`cancelled`, so no data backfill is needed.

### New `SessionFeedback` table

`backend/app/domains/planner/models.py` (planner owns the block; feedback is about the block):

```
session_feedback
├── id              str (uuid, pk)
├── user_id         str (fk users)
├── time_block_id   str (fk time_blocks, unique)   ← one feedback per session
├── focus_rating    int (1–5, not null)
├── work_rating     int (1–5, not null)
├── note            text (nullable)                ← "what could've gone better?"
├── learning_id     str (fk learnings, nullable)   ← set when the note is extracted into a Learning
├── created_at      datetime
├── updated_at      datetime
```

- **`unique` on `time_block_id`** enforces one-feedback-per-session. A user can edit their feedback but not create a second.
- **`focus_rating`/`work_rating` are the required minimum** (the "two taps"). `note` is the optional free-text.
- **`learning_id` is nullable** and is set asynchronously after the LLM extraction runs (see Feedback → Learning flow). It links the feedback to the Learning it produced, so the dashboard can show "this session produced this learning" and so editing/deleting feedback can reconcile.
- **No actual-times columns here.** Actual start/end comes from reality overlay data (Piece 1's `WellbeingEvent` join). This table is purely the user's *subjective* reflection.

### Why not put ratings on `TimeBlock`?

Considered (option B in the brainstorm). Rejected because it would make "did the user leave feedback?" a weird state on `TimeBlock` (nulls vs. populated) and spread the *outcome* truth and the *reflection* truth across one fat row. Keeping them separate means: `TimeBlock` always answers outcome; `SessionFeedback` may or may not exist. Two clean queries instead of one ambiguous row.

## Live-Session Derivation (for future Pieces 3 & 4)

A session is **live** iff:

```python
block.status == "planned" and block.starts_at <= now < block.ends_at
```

No `in_progress` status is stored. Any future feature that needs "what's happening right now" — the distraction-watcher nudge, the post-session ping, a "current session" UI affordance — derives it from this predicate. This avoids the timer-babysitting problem (what if the user forgets to mark it done?) and keeps a single source of truth.

If a future distraction-nudge needs to know "is the user currently being nudged about this session?", that is ephemeral nudge state (Piece 3), not block state.

## Backend Changes

### Status transitions

New service functions in `backend/app/domains/planner/service.py`:

- `mark_session_done(db, user_id, block_id)` — sets `status = "done"`. Allowed from `planned` only.
- `mark_session_missed(db, user_id, block_id)` — sets `status = "missed"`. The status flip carries no payload. If the user wants to say *why* they missed it, that flows through the conversation/replan path in Piece 3 and is logged there — not on the block.

Transitions are one-way out of `planned`: `planned → done | missed | cancelled`. A `done`/`missed`/`cancelled` block cannot transition back to `planned` via these endpoints — to "undo," the user edits/reschedules the block, which is existing planner behaviour (and would reset status to `planned` as part of the edit, since editing a resolved block re-opens it).

### Auto-miss sweep (background)

A new APScheduler job in `backend/app/core/scheduler.py` (pattern already established there with `gcal_ping`), running hourly:

- Finds `focus`/`task` `TimeBlock`s with `status == "planned"` and `ends_at < now - GRACE` (GRACE = 90 min, to allow the post-session ping window to close first).
- Sets `status = "missed"`.

This guarantees every session reaches a terminal state, keeping trend data honest even when the user never engages. The 90-min grace window ensures the post-session reflection ping (Piece 4) has a chance to fire before auto-miss.

### Feedback endpoints

New router mounted under the planner prefix (suggested: extend `backend/app/domains/planner/router.py`), since feedback is *about* a planner block:

- `POST /api/planner/sessions/{block_id}/feedback` — create. Body: `{ focus_rating, work_rating, note? }`. Requires the block's status to be `done` or `missed` (you can't leave feedback on a future `planned` block or a `cancelled` one). Enforces the unique constraint (one per session). On create, kicks off the feedback→Learning extraction (async, fire-and-forget).
- `PATCH /api/planner/sessions/{block_id}/feedback` — edit ratings/note. Re-runs extraction if `note` changed.
- `GET /api/planner/sessions/{block_id}/feedback` — read (for the block's detail view / Piece 5 dashboard drill-in).
- `DELETE /api/planner/sessions/{block_id}/feedback` — remove the reflection (the outcome on `TimeBlock` is untouched).

### Feedback → Learning extraction

Reuses the existing learnings domain (`backend/app/domains/learnings/`). When a `SessionFeedback` with a non-empty `note` is created or updated:

1. Fire-and-forget async task calls the LLM (reuse `LiteLLMClient`, `simple_model` is sufficient).
2. The prompt: given the session context (block title, effort_category, linked goal/task, focus/work ratings, and the note), extract a `Learning` if the note expresses something generalisable. Reuse `LearningCreate` schema (`learnings/schemas.py:23`): `title`, `lesson`, optional `trigger_pattern`, `reframe`, `jarvis_reminder`, `tags`.
3. If a Learning is extracted, persist via `create_learning` (`learnings/service.py:85`) and set `SessionFeedback.learning_id`.
4. Also create a `LearningEvidence` row (`polarity` derived from ratings: high ratings → `followed`, low → `drifted`, neutral → `noticed`) linking the feedback to the Learning with the note as `summary`.
5. If the note is empty or the LLM judges nothing generalisable, no Learning is created — `learning_id` stays null. This is a valid, silent outcome.

This extraction mirrors how the reflect domain and journaling already produce learnings, so the Planner agent's `_get_active_learnings_context` (`day_planner.py:506`) will pick these up automatically with no further wiring.

### Day-read enrichment

`GET /api/planner/day` already returns `scheduled_blocks`. Extend each `focus`/`task` block in the `DayPlan` response with:
- `status` (already present).
- `feedback: { focus_rating, work_rating, note } | null` — joined from `SessionFeedback`.

This is read alongside the reality overlay (Piece 1) in the same response, so the planner grid and the dashboard both get the full picture in one read.

## Frontend Changes

Minimal in this spec — the *surfaces* that write feedback (post-session ping UI, block detail popover) belong to Pieces 3 & 4. This spec defines only:

1. **Block visual cue for resolved status.** `GridBlock` should reflect `done`/`missed`/`cancelled` — e.g. a subtle checkmark/dim/strikethrough treatment. Exact treatment decided during implementation; the requirement is that a user glancing at the grid can tell which sessions are resolved and how.
2. **A feedback form component** (`SessionFeedbackForm.tsx`) capturing the two taps + optional note. This component is reused by both the post-session ping modal (Piece 4) and any block-detail affordance. It posts to the new endpoint. Out of scope here: *when* it's shown.

## Acceptance Criteria

1. A `focus`/`task` block can be flipped to `done` or `missed` via the new endpoints; the status persists and is returned by `GET /api/planner/day`.
2. `POST /api/planner/sessions/{id}/feedback` with `{focus_rating, work_rating}` succeeds; the same block cannot get a second feedback row (409).
3. Feedback with a `note` produces a `Learning` within the existing learnings domain, and that Learning is retrievable and appears in the Planner agent's learnings context. Feedback without a generalisable note produces no Learning (silently).
4. `learning_id` on the feedback row points to the created Learning.
5. The auto-miss sweep flips `planned` blocks whose window ended >90 min ago to `missed`. Verified by setting up such a block and running the job.
6. A `done`/`missed` block shows a distinct visual treatment on the grid (vs. `planned`).
7. `break`/`personal`/`meeting` blocks are unaffected — they keep `planned`/`cancelled` only and never get feedback.

## Dependencies & Sequencing

- **This spec is the keystone.** Pieces 3, 4, 5 all depend on it.
- **Independent of Piece 1** (reality overlay) — the two can be built in either order, though both enrich the same `DayPlan` response.
- The **auto-miss sweep** assumes a post-session ping window exists (Piece 4) for its 90-min grace rationale, but the sweep itself can ship before notifications exist — it just auto-misses everything until then.
- The **feedback→Learning extraction** depends only on the existing learnings domain and LLM client; no new infra.
