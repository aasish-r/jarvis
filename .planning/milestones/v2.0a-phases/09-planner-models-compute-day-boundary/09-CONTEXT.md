# Phase 9: Planner Models + compute_day Boundary - Context

**Gathered:** 2026-05-25
**Status:** Ready for planning

<domain>
## Phase Boundary

Stand up the `planner/` backend domain: the new `time_blocks` table (and `time_block_tasks` junction), the single read-boundary `planner.compute_day(user_id, date) → DayPlan` that every downstream surface (Planner page, Today tile, Telegram replan, weekly summary, AI day-planner) consumes, and the manual slot CRUD service that writes only to `time_blocks` + junction and mirrors the date to `tasks.service.schedule_task(...)`. Mirrors v1.5's `wellbeing.summary()` boundary contract.

**In scope:**
- New `time_blocks` table — `id, user_id, block_type, source, starts_at, ends_at, status, effort_category, notes, created_at, updated_at` (no `task_id` column — M:N via junction)
- New `time_block_tasks` junction table — `(time_block_id, task_id)` composite PK + indices
- New `app/domains/planner/` module: `models.py`, `schemas.py`, `service.py`, `router.py`, `compute_day.py`
- `planner.compute_day(db, user_id, date) → DayPlan` Pydantic model — single read-boundary
- Manual slot CRUD service: `create_slot`, `update_slot`, `cancel_slot` (no hard delete; soft-cancel only) + thin router at `/api/planner/slots`
- Task mirror in slot CRUD: each slot create/update calls `tasks.service.schedule_task(scheduled_date=block_date, scheduled_time=None)` for every linked task — date follows block, time stays user intent
- New helper: `tasks.service.has_committed_block(db, user_id, task_id) → bool` for Phase 10's board-view InlineEdit lock
- `compute_day` reads via Phase-5/7/8 contracts: `today/day_bounds`, `gcal.list_events_for_day`, `guidelines.list_guidelines(status='active')`
- Alembic migration for both new tables
- Backend tests for: model + migration, slot CRUD with mirror, compute_day shape + filters, has_committed_block helper, weekly time_budget aggregation
- No frontend work (Phase 10 owns Planner page UI)

**Out of scope (explicitly):**
- Planner page UI / drag-to-schedule / day-strip nav (Phase 10)
- AI day-planner LLM call + validator (Phase 11) — Phase 9 lands the boundary the validator reads, not the validator itself
- Telegram replan triage / dispatcher (Phase 12)
- Slot notifications / "Start slot" / "End slot" lifecycle hooks (v2.0b)
- `status='in_progress'` and `status='completed'` lifecycle stored values — slots are reservations, not work-states (v2.0b may add)
- Hard weekly-period guideline enforcement (v2.0b)
- Per-category compensation metadata ("can exercise be made up?") — Phase 11 prompt concern
- Recurring-task slot expansion (v2.1 RECUR-01)
- Auto-cron daily plan-proposal / slot notifications (v2.0b)

</domain>

<decisions>
## Implementation Decisions

### DayPlan shape (the single boundary contract)
- **D-01:** **`compute_day` returns a Pydantic `DayPlan` model**, not a plain dict. Diverges from `wellbeing.summary()`'s plain-dict precedent on purpose — by Phase 9 the boundary feeds 4 distinct consumers (Phase 10 UI, Phase 11 LLM, Phase 12 Telegram, future weekly summary), so validation at the boundary catches drift early and FastAPI auto-generates the OpenAPI schema for `/api/planner/day` (Phase 10 consumes this endpoint). Single-user microsecond cost; non-issue.
- **D-02:** **Separated arrays, not a flat timeline.** `DayPlan = {date, scheduled_blocks, gcal_events, unscheduled_tasks, guidelines}`. Each consumer picks the cuts it needs; UI overlays them visually; LLM gets each list with its own prompt section. Mirrors `wellbeing.summary()` shape discipline.
- **D-03:** **`scheduled_blocks[i]` = block + linked-tasks summary list** (joined eagerly, no N+1). Shape:
  ```
  TimeBlockOut {
    id, starts_at, ends_at,
    block_type: Literal['task','focus','break','personal'],
    source:     Literal['manual','ai','telegram'],
    status:     Literal['planned','cancelled'],
    effort_category: str | None,
    notes: str | None,
    tasks: list[TaskSummaryOut]   # may be empty for non-task blocks
  }
  TaskSummaryOut { id, title, priority, effort_category, goal_id, estimated_minutes, completed_at }
  ```
  `tasks` may have multiple entries (parallel tasks in one slot — see D-08). `tasks` is `[]` for `block_type ∈ {focus, break, personal}` typically, but the `block_type` is the source of truth, not the list length.
- **D-04:** **`unscheduled_tasks` = pending tasks with `scheduled_date IS NULL`.** Filter:
  ```
  WHERE user_id = X
    AND scheduled_date IS NULL
    AND status IN ('pending_review','confirmed')
    AND completed_at IS NULL
  ORDER BY priority ASC, due_date ASC NULLS LAST
  ```
  Mirrors the "side panel of unscheduled tasks" UX (PLAN-03). AI day-planner sees the same pool when generating proposals.
- **D-05:** **`gcal_events` is the verbatim normalized list from `gcal.list_events_for_day(user_id, date)`** — no transformation in `compute_day`. Phase 8 already drops `status=cancelled` and preserves the all-day vs timed distinction. Read-through; no caching layer.

### `time_blocks` schema
- **D-06:** **Columns:** `id (uuid str)`, `user_id FK NOT NULL`, `block_type TEXT NOT NULL`, `source TEXT NOT NULL`, `starts_at DateTime NOT NULL`, `ends_at DateTime NOT NULL`, `status TEXT NOT NULL DEFAULT 'planned'`, `effort_category TEXT | NULL`, `notes TEXT | NULL`, `created_at`, `updated_at` (server-default + onupdate). NO `task_id` column — task linkage lives in the junction (D-08).
- **D-07:** **Enums stored as TEXT, validated at boundary by Pydantic `Literal[...]`.** No SQLite CHECK constraints — keeps future enum extensions additive without migration. Mirrors `guidelines` D-01 discipline. Concrete values:
  - `block_type` ∈ `{task, focus, break, personal}` — `task` requires ≥1 row in junction; others typically have empty junction (not enforced at DB level — service layer responsibility).
  - `source` ∈ `{manual, ai, telegram}` — clean attribution for weekly summary + audit.
  - `status` ∈ `{planned, cancelled}` — slots are reservations; "completed"/"in_progress" are NOT valid slot states (D-15 / D-16).
  - `effort_category` ∈ `{deep_work, errand, admin, creative, social, exercise} | NULL` — reuses Phase 7's `effort_category` vocabulary verbatim. NULL means "doesn't count toward any time-budget."
- **D-08:** **`time_block_tasks` junction table** for M:N task↔slot:
  ```
  time_block_tasks (
    time_block_id  TEXT FK → time_blocks.id  ON DELETE CASCADE,
    task_id        TEXT FK → tasks.id        ON DELETE CASCADE,
    PRIMARY KEY (time_block_id, task_id)
  )
  ```
  Replaces the original "task_id FK on time_blocks" sketch from the roadmap, because a single slot can hold multiple parallel tasks (user-validated). compute_day eager-loads via `selectinload(TimeBlock.tasks)`. Junction has no payload columns (`created_at` not needed; the link is the entire entry).
- **D-09:** **Index strategy:** composite `(user_id, starts_at)` on `time_blocks` — every compute_day query filters by user + day-window on starts_at. Junction's composite PK gives lookups in both directions; add `(task_id)` index on the junction for "which slots contain this task" reverse lookup (used by `has_committed_block`).

### Slot lifecycle (the reservation model)
- **D-10:** **A slot is a calendar reservation, not a work-state record.** This is the keystone mental model for Phase 9. Implications:
  - Task completion does NOT mutate slot status. If a 14:00–15:00 slot's task finishes at 14:30, the slot row is unchanged — `task.completed_at` is stored on the task, the rest of the slot is *derived* "freed time."
  - "Free time" is **derived, never stored**. compute_day returns slots verbatim; consumers (UI / weekly summary) compute reclaim:
    ```
    is_active   = starts_at <= now() < ends_at  AND  status='planned'
    freed_at    = MIN(linked_task.completed_at) when ALL linked tasks completed
    free_minutes_in_slot = (ends_at − freed_at)
    ```
  - Slots persist as historical reservations forever. Audit-friendly — Phase 11 audit log + future weekly summary can reason about "you reclaimed 1.5h this week."
- **D-11:** **`status='cancelled'` only via explicit user action.** `cancel_slot` endpoint flips status. No auto-prune when the last task is detached/completed. No hard-delete API (avoids audit gaps). compute_day filters `WHERE status='planned'` by default; cancelled slots aren't surfaced to UI but stay in the table.
- **D-12:** **`effort_category` is set at slot creation time.** For task-linked slots: defaults to the linked task's `effort_category` if all linked tasks share one (common case); user can override. For non-task slots (focus/break/personal): user picks at create time (NULL allowed for break/personal). For Phase 9, the manual slot CRUD endpoints accept it as a request field; downstream phases (10/11) populate it appropriately.

### Task ↔ slot mirror semantics
- **D-13:** **Two distinct concepts; not a 1:1 mirror.**
  - `task.scheduled_date` / `task.scheduled_time` = user **intent** (planning hint, reminder anchor, board-view target time). Set in board view or by initial AI extraction.
  - `time_blocks.starts_at` / `ends_at` = **committed reservation** (the calendar slot). The actual scheduling truth.
  - These are independent. The user can hold an intent at 14:00 and a committed slot at 16:00.
- **D-14:** **`schedule_slot(...)` writes:**
  ```
  INSERT time_blocks (block_type, starts_at, ends_at, source, effort_category, ...)
  INSERT time_block_tasks (slot_id, task_id) for each linked task
  FOR EACH linked task:
    CALL tasks.service.schedule_task(
      task,
      scheduled_date = date(block.starts_at, user_tz),
      scheduled_time = None,    # explicitly do NOT touch user intent
    )
  ```
  Date follows the slot (so the task "belongs to" the slot's day). Time stays as user intent — never overwritten by slot creation/move. Reminder logic (when it lands in v2.0b) fires off `task.scheduled_time`, the user's intent.
- **D-15:** **`update_slot(...)` mirrors the same write pattern.** When a slot's `starts_at` changes day, EACH linked task gets `schedule_task(scheduled_date=new_date, scheduled_time=None)`. When a slot's tasks list changes (add/remove), the join is updated AND any newly-linked task gets the date-mirror; any unlinked task is *not* automatically un-scheduled (`tasks.scheduled_date` stays — the user removing a task from a slot doesn't mean they no longer plan to do it; they'll likely drag it elsewhere, and Phase 10's "delete slot returns task to side panel" UX handles the explicit clear case).
- **D-16:** **`cancel_slot(...)` on a slot with linked tasks does NOT clear `task.scheduled_date`.** The reservation is lifted; the task's intent stays at the same date. User can re-schedule into a new slot or back into the side panel via Phase 10 UX. Aligns with the "intent stays as user set it" rule.
- **D-17:** **`tasks.service.has_committed_block(db, user_id, task_id) → bool`** — single-line helper added in Phase 9:
  ```python
  stmt = (select(TimeBlock.id)
    .join(TimeBlockTask)
    .where(
      TimeBlock.user_id == user_id,
      TimeBlockTask.task_id == task_id,
      TimeBlock.status == 'planned',
      TimeBlock.ends_at >= now(),
    ).limit(1))
  return (await db.execute(stmt)).first() is not None
  ```
  Phase 10 (or a Phase-10-prep PR) wires this into Phase 6's board-view InlineEdit on `scheduled_time` to make it read-only when a future slot exists. Hint copy: "Edit in Planner."

### Guidelines progress shape
- **D-18:** **Per-guideline progress object** (one entry per active guideline whose `dow_mask` covers today, OR whose period is weekly and the week intersects today):
  ```
  GuidelineProgressOut {
    guideline_id, kind: 'time_budget'|'rule', is_hard, dow_applies_today: bool,
    time_budget: {  # present when kind='time_budget'
      category, target_minutes, period,
      current_minutes,            # see D-19/D-20
      week_start: date | None,    # set only when period='weekly'
      days_elapsed: int | None,   # set only when period='weekly'
      days_remaining: int | None  # set only when period='weekly'
    },
    rule: {                        # present when kind='rule'
      type: 'no_meetings_before'|'no_meetings_after'|'protect_block',
      start_time, end_time
    },
    rule_violations: [             # present when kind='rule'; may be []
      {gcal_event_id?, time_block_id?, summary, reason}
    ]
  }
  ```
- **D-19:** **`current_minutes` is computed from slot durations**, not task estimates. Slot-level intent (`time_blocks.effort_category`) is the source of truth — the user might spend 4h focused without ever creating tasks (validated requirement). Query for daily period:
  ```
  SELECT SUM((julianday(ends_at) − julianday(starts_at)) * 1440) AS minutes
  FROM time_blocks
  WHERE user_id = X
    AND status = 'planned'
    AND date(starts_at, 'localtime', user_tz) = today_local
    AND effort_category = guideline.params.category
  ```
  No join with `tasks`. Non-task slots (focus/personal) count as long as `effort_category` matches.
- **D-20:** **Weekly period is supported in compute_day.** Daily plan is aware of weekly goals (user-validated). Same SUM, but window is `[week_start_local_in_user_tz, today_inclusive]` and `period='weekly'`. Week-start is Monday in user's tz. `days_elapsed` = days in [week_start..today] inclusive (1..7). `days_remaining` = 7 − days_elapsed.
- **D-21:** **No pre-computed `pace_status` ('behind'/'on_track'/'ahead') in the boundary.** compute_day surfaces raw `current_minutes`, `target_minutes`, `days_elapsed`, `days_remaining` — that's it. Phase 11 LLM prompt computes pace per-category (work-can-compensate vs exercise-can't); Phase 10 UI applies its own simple rule. Boundary stays opinion-free; pace logic lives where it can be tuned per-category. Compensation metadata ("does this category recover linearly?") is **deferred** — no place to store it in Phase 7 today.
- **D-22:** **Weekly `is_hard` is treated as soft for v2.0a.** Phase 11 validator does NOT reject plans for failing to make weekly progress. Daily `is_hard` is enforced by Phase 11 validator as the roadmap describes (PITFALLS #8 / D-07 in Phase 7). Weekly hard-enforcement deferred to v2.0b — the enforcement story (when does Sunday's plan get rejected? does Monday's? what's an actionable error message at mid-week?) is unclear and shouldn't be guessed at.
- **D-23:** **Rule violations are checked against BOTH gcal_events AND today's planned `time_blocks`.** A `no_meetings_after 14:00` rule flags any GCal event with `start_dt >= 14:00` (timed events; all-day events skipped — they're date-typed, not time-typed) AND any `time_blocks` row with `block_type IN ('task','focus')` and `starts_at >= 14:00`. The user can break their own rules by self-scheduling, and the validator + UI need to see both.
- **D-24:** **`dow_mask` filtering happens in compute_day**, not in the consumer. Each guideline's `dow_mask` is checked against today's day-of-week (in user's tz). Guidelines with `dow_applies_today=False` are still surfaced in the response (UI may want to render them dimmed) but with empty `rule_violations` and `current_minutes=0` — they're inert today. This keeps consumers from re-implementing dow logic.

### Module layout
- **D-25:** **New domain at `app/domains/planner/`** with the standard shape: `__init__.py`, `models.py`, `schemas.py`, `service.py`, `router.py`. Plus `compute_day.py` for the boundary function (its body is meaningfully larger than the average service function — extracting it keeps `service.py` focused on slot CRUD).
- **D-26:** **`app/domains/planner/service.py` exposes the writes:** `create_slot`, `update_slot`, `cancel_slot`. All take `(db, user_id, ...)` per project convention. All call `tasks.service.schedule_task(...)` for the date mirror — never write to other domains' tables directly. Domain isolation rule preserved.
- **D-27:** **`app/domains/planner/compute_day.py` exposes one public function:** `compute_day(db, user_id, d) → DayPlan`. Internal helpers stay private. Body: read slots → eager-load junction tasks → call `gcal.list_events_for_day` → call `guidelines.list_guidelines(status='active')` → call `tasks` filter for unscheduled → evaluate guidelines (D-18..D-24) → assemble `DayPlan`.
- **D-28:** **Router mounts at `/api/planner`:**
  - `GET /api/planner/day?date=YYYY-MM-DD` → `DayPlan` (Phase 10's primary read)
  - `POST /api/planner/slots` → create slot
  - `PATCH /api/planner/slots/{id}` → update slot
  - `DELETE /api/planner/slots/{id}` → cancel (soft) slot
  - All `Depends(get_current_user)` and `Depends(get_db)` per existing convention.

### Timezone discipline (Phase 5 contract)
- **D-29:** **All "today"-bucketing in `compute_day` uses `today(db, user_id)` and `day_bounds(db, user_id, d)`** from `app/core/time.py`. `time_blocks.starts_at` is stored as UTC-aware datetime; the day-window filter is `[start_utc, end_utc)` derived from `day_bounds`. Weekly period uses similar derivation against `week_bounds(db, user_id, d)` — a NEW helper added in Phase 9 to `app/core/time.py` (Monday-anchored, user-tz-aware). It mirrors `day_bounds` but spans 7 days. Lands as part of this phase since `compute_day` is the first weekly-bucket consumer.

### Claude's Discretion
- Whether to use SQLAlchemy `relationship(..., secondary=time_block_tasks)` or model the junction as its own ORM class — the junction has no payload, so `secondary=` is fine; but a class lets future audit columns (e.g., `linked_at`) land additively.
- Pydantic field ordering and naming microdetails (`time_budget` vs `budget`, `rule` vs `rule_def`, etc.) — keep close to D-18's structure but small renames are fine if they read better in JSON.
- Whether the `weeks_bounds` helper computes Monday-as-week-start or Sunday-as-week-start — recommend Monday (ISO 8601 + matches user's `dow_mask` convention `'MTWTFSS'` from Phase 7 D-05).
- How GCal all-day events interact with rule violations — recommend skipping them (rule's `start_time`/`end_time` are time-of-day; all-day events have no start_time) and noting in the rule_violation when gcal events are filtered.
- Whether `compute_day` is also the AI day-planner's read input verbatim or whether Phase 11 builds a transformer. Recommend Phase 11 transforms — the LLM prompt has different shape needs (e.g., it may want unscheduled_tasks sorted differently, or context fields stripped).
- Test-file layout: `backend/tests/domains/test_planner_compute_day.py` for the boundary, `backend/tests/domains/test_planner_slot_crud.py` for the writes, `backend/tests/test_core_time_week_bounds.py` for the new helper.
- Whether to also add `last_modified_by` audit column on `time_blocks` (to disambiguate "ai then telegram-tweaked" vs "manual"). Recommend deferring; `source` carries enough for v2.0a.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Roadmap & requirements (locked)
- `.planning/ROADMAP.md` §"Phase 9: Planner Models + compute_day Boundary" — goal, success criteria, depends on Phases 5/7/8
- `.planning/REQUIREMENTS.md` §"Daily Planner — Manual Mode" — PLAN-09 (the single requirement this phase satisfies)
- `.planning/STATE.md` §"Key decisions locked at roadmap time" — bullets: `time_blocks` is NEW (do not overload `Task.scheduled_time`), `compute_day` mirrors `wellbeing.summary()`, soft is the default for Guidelines

### Pitfalls research (the "why" for adjacent phases)
- `.planning/research/PITFALLS.md` §"Pitfall 8" — soft/hard discipline (drives D-22 weekly-soft decision); §"Pitfall 3" — Phase 11 validator post-pass non-negotiable (motivates compute_day's clean output for the validator)

### Prior phase context (mandatory reads)
- `.planning/phases/05-timezone-foundation/05-CONTEXT.md` — `today(db, user_id)`, `day_bounds(db, user_id, d)` in `app/core/time.py`. Phase 9 adds `week_bounds(db, user_id, d)` to the same module (D-29).
- `.planning/phases/07-guidelines-domain/07-CONTEXT.md` — `effort_category` vocabulary (D-06 in 07), `dow_mask 'MTWTFSS'` format (D-05 in 07), Pydantic discriminated unions for `params`, locked consumer-contract signature `list_guidelines(db, user_id, status='active')` (D-16 in 07).
- `.planning/phases/08-google-calendar-oauth-read-only/08-CONTEXT.md` — `gcal.list_events_for_day(user_id, date) → list[GCalEventResponse]` is the read-through boundary (D-22 in 08); GCal events are normalized server-side (D-09 in 08); cancelled events already filtered.

### Existing code (the surface to mirror / consume)
- `backend/app/domains/wellbeing/service.py:summary()` — single-boundary pattern precedent. Compute_day mirrors this discipline (separate-arrays return shape, all reads through one function).
- `backend/app/domains/guidelines/service.py:list_guidelines` — Phase 7's locked consumer contract; compute_day calls this with `status='active'`.
- `backend/app/domains/gcal/service.py:list_events_for_day` — Phase 8's read-through; compute_day calls this verbatim.
- `backend/app/domains/tasks/service.py:schedule_task` (line 98) — the date/time mirror entry point. Slot CRUD calls this for every task in the slot's junction.
- `backend/app/domains/tasks/models.py:Task` — `scheduled_date`, `scheduled_time`, `effort_category`, `priority`, `status`, `completed_at`, `estimated_minutes`, `goal_id` are read by `compute_day` for the unscheduled list and the per-block task summary.
- `backend/app/domains/goals/models.py` — closest backend analog for the new `time_blocks` table shape (user-scoped, status-tracked, single-table, list/get/create/update/delete service shape).
- `backend/app/core/time.py` — `today()`, `day_bounds()` from Phase 5; ADD `week_bounds()` here.
- `backend/app/core/models.py:Base` — every new model uses this base.
- `backend/alembic/versions/` — migration patterns; Phase 9 adds one revision creating both `time_blocks` and `time_block_tasks`.
- `backend/app/main.py` — register the new `planner.router` here.

### Conventions
- `CLAUDE.md` (root) — domain isolation, `user_id` scoping, paper.design rule (irrelevant here, no UI), no raw DB in routers.
- `backend/CLAUDE.md` (if exists) — async SQLAlchemy patterns; service-function arg ordering (`db: AsyncSession`, then `user_id: str`).
- `.planning/codebase/CONVENTIONS.md` §"Function Design" — async-everywhere, `db` first, `user_id` second.
- `.planning/codebase/STACK.md` — SQLAlchemy 2.x async, Pydantic v2, FastAPI; `litellm` not used in this phase.

### Memory (locked feedback applicable here)
- `feedback_sqlite_json_contains.md` — DON'T model junction as `task_ids: JSON list[str]`; junction TABLE is the right move (D-08). The substring trap motivates this directly.
- `feedback_fail_loud_not_silent.md` — if `compute_day` can't satisfy a query (e.g., user_id has no row in `users.timezone`), surface the error rather than silently returning UTC-bucketed defaults. (Phase 5 already enforces NOT NULL DEFAULT, so this should be unreachable; but the discipline applies.)
- `feedback_feature_infra_pairing.md` — Phase 9 has no secrets/IAM/GCS dependency; no terraform changes expected.

### v1.5 prior-art (don't reinvent)
- `wellbeing.summary()` shape, `_ensure_utc` discipline, `recompute_rollups()` idempotency — Phase 9's read-side patterns echo all three.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`wellbeing.service.summary()`** — read-side boundary template. Phase 9's `compute_day` follows the same shape: take `(db, user_id, date)`, return a structured dict/model, no caching, fresh per call.
- **`goals/` domain** — closest analog for the slot CRUD service + thin router pattern. Copy the file shape; swap entity-specific fields.
- **`guidelines.service.list_guidelines(db, user_id, status='active')`** — the locked consumer contract. compute_day passes `status='active'` to filter archived.
- **`gcal.service.list_events_for_day(db, user_id, date)`** — already returns normalized, cancelled-filtered, all-day-aware events. compute_day calls this directly.
- **`tasks.service.schedule_task(db, task, scheduled_date, scheduled_time)`** — the only sanctioned write to `Task.scheduled_*`. Slot CRUD calls this for the date mirror.
- **`app/core/time.py:today()` / `day_bounds()`** — every "today"-bucket query in compute_day uses these. Phase 9 ADDS `week_bounds()` for weekly time_budgets.
- **SQLAlchemy 2.x `selectinload`** — used elsewhere for eager-loading 1:N relations; compute_day uses it on `TimeBlock.tasks` (M:N) to avoid N+1.

### Established Patterns
- **Single-boundary read contract** — wellbeing.summary precedent. compute_day MUST be the only way other domains/UI surfaces read the day's plan. No domain reaches into `time_blocks` directly except `planner/`.
- **Pydantic discriminated unions for kind-driven params** — Phase 7's `guidelines` domain set the precedent (07-CONTEXT D-01). Phase 9's `GuidelineProgressOut` reuses the same pattern in reverse (output shape varies by guideline kind).
- **Per-user data scoping** — every query in `compute_day` and slot CRUD starts with `user_id`. Junction queries scope through `time_blocks.user_id`.
- **Async SQLAlchemy** — `db.execute(select(...).filter_by(user_id=...))` + `await db.flush()`; no sync calls.
- **Routers thin, services fat** — slot CRUD router validates Pydantic → calls service → returns response.
- **No barrel exports** — `from app.domains.planner.compute_day import compute_day`, not from `__init__.py`.
- **TEXT enum + Pydantic Literal at boundary** — `block_type`, `source`, `status`, `effort_category` all stored as TEXT, validated at the API boundary by Pydantic. No SQLite CHECK constraints.

### Integration Points
- **Phase 5 helpers (Phase 9 consumes + extends):** `compute_day` calls `today(db, user_id)`, `day_bounds(db, user_id, d)`. Phase 9 ADDS `week_bounds(db, user_id, d)` to `app/core/time.py` for weekly time_budget aggregation (D-29).
- **Phase 7 service (Phase 9 consumes):** `compute_day` calls `guidelines.service.list_guidelines(db, user_id, status='active')` exactly per the locked signature. Per-guideline `dow_mask` and `params` are evaluated against today's gcal events + planned time_blocks.
- **Phase 8 service (Phase 9 consumes):** `compute_day` calls `gcal.service.list_events_for_day(db, user_id, date)`. Read-through; `compute_day` does no caching of its own. Phase 8's connection-status logic (`get_connection_status`) is independent — `compute_day` simply gets `[]` events when GCal is disconnected/reauth_required.
- **Tasks domain (Phase 9 consumes + extends):** `compute_day` reads `Task` rows for the unscheduled list (D-04) and via `selectinload` for per-slot task summaries. Phase 9 ADDS `tasks.service.has_committed_block(db, user_id, task_id) → bool` (D-17) — a cross-domain READ helper, fine because it's read-only and stays in the tasks service module (domain isolation preserved).
- **Phase 10 (downstream consumer — out of scope here):** `GET /api/planner/day` is the read endpoint. Phase 10's React Query hook `useDayPlan(date)` consumes the `DayPlan` Pydantic model directly via TypeScript types generated from the OpenAPI schema (or hand-written `frontend/src/types/api.ts` additions).
- **Phase 11 (downstream consumer — out of scope here):** AI day-planner reads `compute_day` output as input context. Validator post-pass reads slots + gcal_events to check overlap; reads `is_hard` daily Guidelines for hard-enforcement; reads weekly Guidelines as soft signal only (D-22).
- **Phase 12 (downstream consumer — out of scope here):** Telegram replan dispatcher (`planner/actions.py`) calls Phase 9's slot CRUD endpoints (`update_slot`, `cancel_slot`) — no new write paths in Phase 12.
- **No frontend in this phase** — TS types for `DayPlan` arrive in Phase 10.
- **No infra/secrets** — no terraform / GCS / IAM changes. Pure backend SQL + Python.

</code_context>

<specifics>
## Specific Ideas

- **"We still need tasks time for reminders etc. Also recurring events etc."** — locked the "two clocks" mental model: `task.scheduled_time` is intent (drives reminders, recurrence anchors); `time_blocks.starts_at` is committed reservation. Drives D-13/D-14/D-15.
- **"Use the task scheduled date and time to help plan the day."** — confirms `compute_day` should expose both intents and commitments to Phase 11's LLM (it can see "user intended 14:00" alongside "user committed 16:00").
- **"Since a task can be overdue the time block would be source of truth on when a task is done."** — slots persist as historical truth; reading "when did this task actually run" is a join through the junction (deferred follow-up — useful for analytics in v2.0b weekly summary).
- **"If work in a slot was cancelled or marked done… it can just become free time."** — locked D-10/D-11: free time is derived, slots persist forever as historical reservations, no auto-prune.
- **"A slot need not just hold 1 task. It can hold multiple too. Eg: 2 tasks which can be executed in parallel."** — drove the M:N junction (D-08), replacing the original single-FK sketch from the roadmap.
- **"I might be just doing random housekeeping work."** — locked D-12 / D-19: slot's own `effort_category` is the budget-counting source of truth; tasks are not required for time-budget progress.
- **"Daily plan should be aware of weekly goals."** — locked D-20/D-21/D-22: weekly time_budgets DO appear in compute_day output with current/target/days-elapsed/days-remaining; pace logic stays out of the boundary; weekly hard-enforcement deferred to v2.0b.
- **"If user wants to exercise 3 days a week and if the future days can't accommodate it then it should be included in today's plan right?"** — confirms LLM should reason about this; logic lives in Phase 11 prompt, not Phase 9 boundary. Compensation behavior is category-dependent (work compensates; exercise doesn't) — deferred metadata noted.
- **"Maybe we don't even need to show a scheduled task if it is not slotted for today but let's think more on this later."** — deferred to Phase 10 (board-view filter behavior).

</specifics>

<deferred>
## Deferred Ideas

**Within v2.0a (Phase 10/11/12 to handle):**
- Phase 10 board-view InlineEdit lock on `scheduled_time` when a slot exists for the task — Phase 9 lands the helper (D-17), Phase 10 wires the UI behavior.
- Phase 10 board-view: hide tasks scheduled for a different day until they're in a slot — Phase 9 has not pre-judged this; UX call lives with Phase 10.
- Phase 11 LLM prompt: per-category pace reasoning (work vs exercise vs calories compensation behavior).
- Phase 11 audit-log shape for plan-generation events — `source='ai'` slots get logged via `ai_audit_logs` per AIPLAN-08; format TBD.

**Deferred to v2.0b:**
- `status='in_progress'` and `status='completed'` lifecycle states — slot start/end notification triggers (EXEC-01/02). v2.0a's enum is `{planned, cancelled}` only.
- Weekly hard-enforcement in the validator — when does Sunday's plan get rejected for unmet weekly budget? Open design question.
- Slot-start auto-cron (EXEC-03/05).
- Per-effort-category compensation metadata (does category recover linearly?) — Phase 11 prompt handles this, but eventually it might want to be data on the guideline or category.
- Slot mutation history / `last_modified_by` audit column.
- "Reclaimed time" weekly summary view ("you reclaimed 1.5h this week from finishing tasks early").

**Deferred to v2.1:**
- Recurring task slot expansion — RECUR-01/02. Junction model is forward-compatible; recurring instances will spawn their own slots without schema change.

**Deferred indefinitely / out of scope:**
- Hard-delete API for slots (always soft-cancel) — preserves audit history.
- Cross-day slot spans (e.g., overnight focus 22:00–02:00) — `time_blocks.starts_at`/`ends_at` allow it physically, but compute_day's day-window filter and Phase 10 UI's day-grid don't render them. If/when needed, design the day-boundary semantic explicitly.
- Slot templates / recurring slot patterns ("every Tuesday 9–11 deep work") — declared via Guidelines today (`protect_block`); revisit if explicit templates emerge.

</deferred>

---

*Phase: 9-Planner Models + compute_day Boundary*
*Context gathered: 2026-05-25*
