# Planner domain

Owns the day plan: scheduled **slots** (time blocks), recurring **slot series**, focus sessions, and session feedback. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `TimeBlock` (a materialized occurrence), `SlotSeries` (a recurrence rule), `SessionFeedback`; M:N `time_block_tasks`.
- `schemas.py` — request/response models (`DayPlan`, `TimeBlockOut`, `SuggestedPlanOut`, `MomentumOut`, …).
- `service.py` — all behavior: slot CRUD, completion, focus sessions, momentum, snooze/cancel, notification scheduling.
- `recurrence.py` — recurrence rule math and lazy materialization (`ensure_series_materialized`, `mask_from_weekdays`).
- `compute_day.py` — assembles the `DayPlan` for a date.
- `handoff.py` — `select_tasks_in_order`, the board's ordered candidate selection.
- `suggest.py` — the deterministic suggested-plan packer behind `POST /suggest`.
- `router.py` — HTTP surface, mounted at `/api/planner`.

## Model and invariants

- `TimeBlock.status` ∈ `planned | in_progress | done | cancelled`. There is no stored `missed` (ADR-0035): the migration backfilled `missed` rows to `planned`, and the day surface derives "past and unanswered" from `planned` + `ends_at < now`. A cancelled block's `cancellation_reason` is its drop reason.
- `TimeBlock.block_type` ∈ `focus | meeting` (ADR-0050). A **focus** block is work the day asks of you: the coaching day loop lists it, the end-of-slot check-in pushes for it, and it is the only kind in focus trends, the plan-vs-reality overlay and session feedback/resolution. A **meeting** is a fixed-time block that is the shape of the day, not work you keep or drop: no check-in, no day item, no trend or reality overlay. Tasks attach to either kind; the kind is not derived from content. `task`, `break` and `personal` were retired by migration `2026_10_28_slot_types` (`task`→`focus`, `personal`/`break`→`meeting`).
- At most one `in_progress` block per user (partial unique index `uq_time_blocks_user_in_progress`).
- Series occurrences are unique per `(series_id, starts_at)` (`uq_time_blocks_series_start`).
- Recurring slots are a `SlotSeries` plus per-occurrence exceptions. `scope` is `this | following | all`; occurrences are ordinary `time_blocks` materialized lazily and tracked by `materialized_through`.
- A series is a **time container, not content**: it holds no tasks. An individual **occurrence** may carry that occurrence's tasks through the ordinary `time_block_tasks` junction. Task links are occurrence content, applied to the edited occurrence on every slot-write path (the plain update and this/following/all series edits), so a series operation never silently drops them; a task-only save goes through the plain slot update, which preserves `series_id`. The implicit **date mirror** (each linked task follows its slot's local day) moves only **open** work: a `done`/`skipped` or soft-deleted link is attached but never re-dated, because `schedule_task` on a resolved row would flip it back to `scheduled` and clear `completed_at` — editing a session un-crossed the user's finished task on 2026-11-04, leaving an open copy beside the crossed-off one (`_mirror_task_days`). New occurrences materialize empty: no series→task defaults, rotation or auto-population, and a brand-new repeating slot still cannot take tasks at create (the copy points at adding them to a single occurrence afterwards). The block editor shows the task picker for an existing occurrence — for a running focus session it opens content-only (task picker, no clock fields; the top bar's running-focus chip owns the end) — and the end-of-slot check-in lists the attached tasks (web + Android).
- Completion is **witness-first**: gold fill + one witness line, momentum on Progress only. No streaks, points, or currency. See `docs/adr/0006-witness-first-momentum.md`.
- Focus sessions are `TimeBlock`s with `block_type="focus"`. `start_focus_session` opens the one running session (`in_progress`, no end); `finish_focus_session` stamps its end and marks it `done`. `create_focus_session` creates one from a duration and/or window: a window that has already ended (within a minute of now) is recorded `done` — "a 1 hour focus session ending now" — while a later window is `planned`. A supplied duration must agree with a supplied window; durations are 1–1440 minutes. The Assistant reaches this through `planner.create_focus_session`. `start_focus_session` also takes optional `task_ids`: a new session starts with the work attached, and when a session is already running those tasks are **added to it** (union, never a second block). The session keeps its own title (`Focus session`) and life area — they are its identity, not derived from whichever tasks are linked — so a task-only update on a running session keeps both (mixed work/personal links cannot fail on the derivation) and a link write leaves `status=in_progress` / `ends_at NULL`. `planner.start_focus` carries this to the Assistant, and the web UI's running-block editor is content-only (task picker, no clock fields). Only `finish_focus_session` writes the end: `update_slot` rejects a non-null `ends_at` on an `in_progress` block, so no generic write can close a running session. `planner.finish_focus` without a `block_id` ends the running session found by `get_running_focus` and only if it is a focus block, so the top-bar chip's Finish can never end a non-focus block (#572); the web chip reaches it through the `finish_focus` action on `planner.dayCalendar`.
- One tick completes a block: `complete_slot` accepts a `planned` block and writes `done` with the summary/momentum witness; the coaching day loop treats that status as the outcome (tick = done, cancel = dropped). There is no sweep, no stored `missed` and no separate resolution workflow: the gesture that ends the item writes the record, and a cancelled block keeps its optional reason in `cancellation_reason`.
- The only automatic prompt is the end-of-slot check-in (#209): `sync_slot_notifications` schedules exactly one `focus_checkin` push per **planned** focus block at `ends_at + CHECKIN_GRACE_MINUTES` (10), deep-linking to `/planner?slot_id=<id>&action=resolve`, which scrolls to and highlights the block so its own tick/cancel gestures are the resolution. Done, cancelled and `in_progress` blocks carry none; meeting blocks get none; lead/start reminders are unchanged. `task_checkin` is retired but stays in the cancellation set so a pending row from before the type collapse cannot fire for a resolved block.
- Focus-session hooks (#557): starting a **new** session (`start_focus_session`; resuming the running one sends nothing) and moving an `in_progress` block out of it (`finish_focus_session`, `undo_start_focus`, `cancel_slot`, `restore_slot`) each call `notifications.service.send_focus_window` with the block id. `sync_slot_notifications` also sends it for any change to a focus block whose time covers now (a planned block ticked, dropped, restored or moved while its window runs, or a finish undone): a silent, FCM-only, high-priority `focus_window` push that wakes the Android pause watcher so it refreshes its focus context. It shows nothing and is not gated by push level (see the notifications README).
- PATCH updates are restricted to `_UPDATABLE_FIELDS` (title, starts_at, ends_at, block_type, effort_category, notes).
- Day bucketing goes through the user-local clock (`app.core.time`); slot writes declare `dayPlan` / `momentum` / `tasks` effects through `write_effect(EffectResource.*)`; block-feedback lesson extraction builds its client with `get_llm_client()`.
- **Times in Assistant- and UI-facing payloads are the user's local wall clock** (`YYYY-MM-DDTHH:MM` in `user_tz`), never the stored UTC instant. One renderer does this for every planner capability that returns a time — `show_day`, the slot writes (`create_slot`/`update_slot`/`uncomplete_slot`/`create_focus_session`/`restore_slot`), `start_focus`/`finish_focus`, and the `planner.sessionResolution` payload (`_local_wall_clock`, `app/ai/capabilities/planner.py`). The Assistant is told "now" is local and that tool datetimes are local, so a UTC echo reads as a planner failure: on 2026-10-24 a correctly stored 14:53–16:23 IST slot came back from `create_slot` as 09:23–10:53, the Assistant told the user the planner had stored it wrong, then retracted after `show_day` showed the local times. A write result and a `show_day` read of the same block must stay identical (`tests/test_planner_capability.py`). REST slot routes and `GET /day` already serialize local-aware instants (`+05:30`); `GET /device/today` still returns naive UTC and is the one route not yet on this convention.
- Undo crosses the same domain seam as the forward write: `restore_slot` applies a captured slot snapshot through `update_slot` for its restorable fields (plus status/cancellation/series directly) and then resyncs reminders and declares the day/momentum Effects; `restore_session` restores a session's status + feedback and resyncs reminders and declares day/momentum; `undo_start_focus` deletes the running focus block, resyncs its reminders (cancelling any pending slot notifications) and declares the day Effect, matching the forward `start_focus_session`. The hidden `planner.restore_slot` / `planner.restore_session` / `planner.undo_focus_start` capabilities are thin adapters over them. Starting a session with tasks undoes by deleting that session (the links cascade; the tasks themselves keep the scheduled day the attach mirrored). Adding tasks to a session that was already running undoes through `planner.restore_slot` with the session's pre-write task set, leaving it `in_progress` with no end; like every slot task-link undo it restores the links only, not the tasks' mirrored scheduled day.
- The session-resolution payload (`build_session_resolution_payload`, `app/ai/capabilities/planner.py`) includes each slot's `tasks` (id + title) so the check-in screen can list them (#141); both the web check-in and Android render them (#236).

## Endpoints (`/api/planner`)

- `GET /day` — full `DayPlan` for a date (defaults to the user's today). The `unscheduled_tasks` rail is the tasks domain's read (`tasks.service.plannable_tasks`): the planner contributes only which tasks are already attached to the day's planned blocks (`exclude_ids`), so it never duplicates the "what does this day owe?" predicate (ADR-0020).
- `POST /slots`/`PATCH`/`DELETE /slots/{id}` — create, update, cancel a committed slot. `DELETE` takes `scope`.
- `POST /slots/{id}/complete` and `/uncomplete` — completion lifecycle; returns summary, today's counts, milestone.
- `POST /slots/{id}/cancel` — the cancel gesture: `{reason?, scope?}` (`this | following | all`); `this` cancels the occurrence with its reason, `following`/`all` also end/delete the series through `delete_slot`. `DELETE /slots/{id}` remains for the Assistant's destructive delete and takes the same optional `reason` query.
- `POST /slots/{id}/snooze` and `/cancel` — action endpoints used by notifications and chat.
- `GET /momentum` — Progress-page momentum.
- `POST /suggest` — deterministic suggested times for the board→Planner handoff (see below). A **read**: no slot, notification or audit write and no LLM call; an empty candidate set is `200` with empty lists.
- `POST /focus-sessions/start` and `/focus-sessions/{id}/finish` — focus sessions (409 if one is already running). `finish` accepts a JWT **or** a paired device token (`get_user_from_jwt_or_device`) so the phone can end a session. `GET /device/tasks` rows carry `id`, `title`, `priority`, `life_area`, `status`, `due_date`, `scheduled_date`, `estimated_minutes`, `effort_category`.
- `POST /sessions/{id}/done|feedback`, `PATCH/DELETE /sessions/{id}/feedback`, `GET /sessions/{id}/feedback`. Session feedback is for a done focus block (ratings + optional note); there is no missed-session feedback. A note that states a lesson is saved by `save_feedback_lesson` as a `lesson` memory under Planning with the note as its quote (an edited note rewrites it, a note that stops stating one forgets it); no evidence is recorded and the feedback payload has no `learning_id` (#552).
- Device-scoped (`/device/*`) endpoints for the wellbeing app, authenticated with `get_device_from_token` and scoped to `device.user_id`:
  - `GET /device/today` — today's slots (with `life_area` and attached `tasks`).
  - `GET /device/tasks` — the Today tab's day read, now the additive envelope `{tasks: [...], quotas: [...]}` (#279). `tasks` is the tasks the day still owes, each carrying its life area; `list_due_tasks` is a thin wrapper over the tasks domain's `plannable_tasks`, so it shares the web rail's predicate and order. **Threshold parity:** the web semantics are canonical and half-open (`due_date < today`, `scheduled_date < today`), so a task scheduled *for today* is no longer listed here (the device read used to use `<=`); a task due today that is still unscheduled confirmed/pending-review remains listed. `quotas` is the tasks domain's derived `QuotaCard` list (`quota_statuses(..., include_met=False)`), so Today is actionable like the board: a met quota is absent here (the web week line still states it). The envelope is additive — old APKs already tolerated the `{"tasks": [...]}` wrapper, so they keep reading the same rows and simply ignore `quotas`.
  - `POST /device/tasks` — create a task from the Today tab's "+ Add task" through the tasks domain's one creation service (`creation.create_task_request`), so the phone runs the same ADR-0039 policy: an **open** same-intent task returns the same `409 similar_tasks` envelope as the JWT create route, while a task the user **completed** recently is created and the `201` adds `completed_match` + `completed_match_note` (additive; the shipped Android client ignores it until a later release renders the line, #313). The dispatcher owns the `confirmed`/`scheduled` status default.
  - `POST /device/quota/{series_id}/log` — log one quota completion for the device user's **local today** (`{}` body; the day is never client-supplied). It goes through `log_quota_occurrence`, so the ordinary done task carries the series link and the `quota_target` snapshot; a duplicate day is `409`, a date-set series/stopped quota is `400`, an unknown or foreign series is `404`. The route commits, then returns the recomputed `QuotaCard` (met included) so the phone can reconcile without a second read. Like the other device writes it appends no Conversation message.
  - `POST /device/slots/{id}/complete` — mark a slot done with the same completion summary as the JWT route, **without appending a Conversation message**.
  - `POST /device/slots/{id}/snooze|cancel|feedback` — the notification/chat action endpoints.

## Board handoff (`POST /api/planner/suggest`)

The whiteboard's **Put today on the calendar** navigates to `/planner?from=board` with route state `{taskIds, date}` (TODAY's cards in manual order). The Planner then calls `POST /api/planner/suggest`; nothing is booked by the navigation or by the suggestion — the returned windows are ghost blocks until the user accepts one, and accepting goes through the ordinary `POST /api/planner/slots` write. The handoff is deterministic: no model is called.

Acceptance is honest and single-flight in the client (`frontend/src/hooks/useSuggestedPlan.ts`): a ghost block is marked accepted only after its `POST /slots` write resolves; a failed write leaves it pending (still retryable) and shows an inline error instead of a ✓. Approve All writes the pending blocks individually, marks only the ones that landed accepted, reports how many failed, and leaves the rest pending; while any write is in flight the bulk action and the per-block accept controls are disabled so a double click cannot create two slots. The server contract is unchanged and `create_slot` stays non-idempotent — the client is responsible for one write per accepted block.

Request: `{date?: "YYYY-MM-DD", task_ids?: string[]}`. `date` defaults to the user's local today (an invalid date is `400`). `task_ids` is the board's ordered selection, narrowed through `handoff.select_tasks_in_order`: the order is preserved, tasks already attached to a block are skipped, and an unknown/foreign id is `422`. Absent `task_ids` means the computed day's `unscheduled_tasks` in their computed order.

Response:

```json
{
  "date": "2026-10-24",
  "blocks": [
    {
      "starts_at": "08:50",
      "ends_at": "09:20",
      "block_type": "focus",
      "life_area": "work",
      "task_ids": ["<task id>"]
    }
  ],
  "skipped_tasks": [{"task_id": "<task id>", "reasoning": "No room left today."}]
}
```

Suggested-times rule (user-approved, `suggest.build_suggested_plan`):

- **Start.** For the user's today, the next 5-minute mark from the local "now" (a suggestion never starts in the past — QA F-01/F-02). Any other day starts at 09:00 local.
- **Duration.** `estimated_minutes`, default 30, floor 5; no rounding beyond the initial 5-minute start.
- **Packing.** Tasks keep the given order; each takes the earliest free interval that fits after the previous block. Planned/in-progress slots with an `ends_at`, and timed Google Calendar events, are immovable. All-day GCal events deliberately do not block (they carry no busy hours).
- **Shape.** Only `block_type="focus"` blocks — never breaks or padding. A task that cannot fit before 22:00 local is reported in `skipped_tasks` with the one fixed reason `No room left today.`; later tasks still try the remaining room.
- **Empty.** An empty board/selection is a quiet `200` with `blocks=[]` and `skipped_tasks=[]` (QA F-03), never a 4xx/5xx.

## Frontend

- `frontend/src/pages/Planner.tsx` (route `/planner`), `api/planner.ts` (`suggestPlan`), `types/planner.ts`, `hooks/useDayPlan.ts`, `hooks/useSuggestedPlan.ts`, `hooks/usePlannerSlots.ts`.
- Registered View Components: `planner.dayCalendar` (Pane) and `planner.sessionResolution` (Pane). There is no `planner.dayPlan` proposal Pane: the board handoff renders its suggestion inline in the Planner.
- Time grid is **48px per 30-minute row** (96px/hour); 15-minute blocks render at 24px and must not be visually clamped to 30 minutes (`TimeGrid.tsx`, `PaneDayGrid.tsx`, `ResizeHandle.tsx`).
- A Pane may mount its own `DndContext`; the day-calendar Pane supports move/resize.

## Tests

- Backend: `backend/tests/domains/test_planner_*.py`, `backend/tests/test_planner_*.py`. `test_planner_suggest.py` pins the deterministic packer and the `/suggest` contract; `test_planner_handoff_task_ids.py` pins the ordered selection; `test_planner_compute_day.py` pins the rail (soft-delete exclusion, ordering); `test_planner_device_routes.py` pins web/device parity through the shared day read; `test_planner_completion.py` pins the completion transitions and milestones; `test_auto_miss_retired.py` / `test_gcal_scheduler.py` pin that no auto-miss sweep runs any more; `test_item_reasons_migration.py` pins the migration that removed stored `missed`; `test_slot_types_migration.py` pins the focus|meeting backfill.
- Frontend: `frontend/src/__tests__/pages/Planner.test.tsx`, `__tests__/PlannerHandoff.test.tsx`, `__tests__/hooks/useSuggestedPlan.test.tsx`, `__tests__/hooks/usePlannerSlots.test.tsx`, `__tests__/lib/plannerSlots.test.ts`.
- The day payload (`compute_day`) carries no guidelines or rule compliance and makes no model call: opening the Planner never audits rules. The focus target in `digital_wellbeing.focus_summary.required_focus_minutes` comes from rule memories (see the mental README).
