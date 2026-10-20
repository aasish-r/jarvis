# Timetable domain

The user's declared weekly structure — "deep work 10–12 and 14–16 on weekdays", "sleep 22:30–06:45" — and the free-block arithmetic the coach depends on. Declared windows are a decision, not a pattern, so they cannot be inferred (HANDOFF §14, Ruling 10); the inferred sleep layer only seeds the first draft. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `RoutineWindow`: one recurring weekly window (`kind`, `source`, `weekdays` mask, local `start_time`, `duration_minutes`). No instants are stored.
- `schedule.py` — pure weekly arithmetic: weekday masks (`MTWTFSS`, planner convention), overlap validation, per-local-day interval expansion (including cross-midnight spill), busy union and free-interval complement. No DB, no clock.
- `signals.py` — the declared-vs-inferred **sleep shape gap** observation (`declared_vs_inferred_gap`); no coaching dependency.
- `schemas.py` — request/response models for the `/api/timetable` surface.
- `service.py` — `get_timetable`, `seed_timetable`, `replace_timetable`, `free_blocks`; owns the `timetable` Effect.
- `router.py` — HTTP surface mounted at `/api/timetable`.

## Model and invariants

- `routine_windows`: `kind ∈ {sleep, work, focus, life, play}`, `source ∈ {declared, inferred}`, `weekdays` (Mon-first `MTWTFSS`, `-` off), `start_time` local wall clock, `duration_minutes` 1..1440 (may cross midnight). Unique `(user_id, kind, weekdays, start_time)`; index `(user_id, kind, source)`; checks on kind/source/duration.
- Windows are **structure, not plan**: they never materialize into `TimeBlock`s and are deliberately not a `SlotSeries` (which plans blocks). Recurrence is stored as local wall clock and converted per local day at read time, so DST and travel are correct without stored offsets.
- `source=inferred` rows exist only as the seeded draft; the correction pass rewrites the set as `declared`. Free blocks are computed from declared windows only — a draft is not the user's choice.

## Endpoints (`/api/timetable`, session-authenticated)

- `GET /api/timetable` — windows plus `status ∈ {not_configured, draft_from_inference, declared}`.
- `POST /api/timetable/seed` — idempotent first-draft seed from #194's usual sleep window; returns `{seeded, reason, timetable}` where `reason ∈ {seeded, already_configured, no_inference}`.
- `PUT /api/timetable` — the one short correction pass: atomically replaces the whole set with declared windows. `422` for an incoherent structure.
- `GET /api/timetable/free?start=<date>&days=7` — free intervals per local day (`days` 1..31).

## Behavior and gotchas

- **Seed:** only sleep is seeded (the only inferred layer with data today), from `sleep.service.read_sleep_inference(...).usual_window` — bed time, median duration, all 7 weekdays. No signal-eligible sleep evidence means no draft (`no_inference`), never a fabricated one. Any existing window makes the seed a no-op, so it cannot overwrite a corrected timetable.
- **Correction:** replace-all is the "correct once" pass and every later edit. Per-weekday editing is expressed through each window's weekday mask. Validation rejects unknown kinds, no weekdays, bad mask/duration, >64 windows, and **overlapping windows of the same kind** (including cross-midnight spill into the next weekday). Overlaps across kinds are allowed and intentional structure layers — "work 09:00–17:00" with "focus 10:00–12:00" inside it — because free-block arithmetic unions them.
- **Free blocks:** busy = declared windows (with the previous day's cross-midnight spill) ∪ cached calendar intervals ∪ committed planner blocks (`planned`/`in_progress`; `missed`/`done`/`cancelled` are not committed time). Free = the day minus busy, floored at `MIN_FREE_BLOCK_MINUTES = 10` (v1 default; #197 may add per-kind minimums).
- **Honest degradation:** free time requires both declared windows and a **fresh calendar day** (`gcal.read_busy_for_day` status `ok`). `not_configured` = no declared windows; `calendar_unknown` = disconnected/unknown/reauth; `calendar_stale` = cache older than the freshness window. In those states `free` is empty — a disconnected calendar never produces a time to offer (#169, #197). `calendar_status` exposes the underlying #169 status.
- **Gap signal:** `signals.declared_vs_inferred_gap` compares the declared sleep window (dominant weekday coverage) with #194's usual sleep window and reports the worst bed/wake deviation when it is ≥ 45 minutes over ≥ 4 signal-eligible nights. It is registered on `coaching.reads.SIGNAL_READS` as `timetable_gap_read` (`kind="timetable.sleep_shape_gap"`, pattern priority, 14-day cooldown, ref-less). v1 covers only sleep; desk-time/activity inference and calendar-collision shape gaps are later work (#197/#198). The `coaching → timetable` import edge is the only one between the two domains; timetable never imports coaching, so the import graph stays acyclic.
- Writes declare the `timetable` Effect. The capability registry (`coaching.*`) is #176's file — no capability is registered here.

## Frontend

- None in wave 2. The correction pass is exercised through the REST surface; the visible timetable/settings surface is decided when wave 3 UI work starts (#174).

## Tests

- `backend/tests/domains/test_timetable.py` — model/seed/correction/validation/HTTP surface, mask parity with the planner.
- `backend/tests/domains/test_timetable_free.py` — free-block arithmetic, cross-midnight spill, committed blocks, degraded calendar states, route shape.
- `backend/tests/domains/test_timetable_signals.py` — gap observation and `SIGNAL_READS` registration/selection.
- Migration M6 `2026_10_20_routine_windows` (chained on `2026_10_20_coaching_commitments`) creates `routine_windows`; verified up/down on a scratch DB and pinned by `test_timetable_migration.py`.

## References

- Issue #195; epic #163 (prerequisites).
- Design record: HANDOFF §14 (two layers, the gap is a signal), Ruling 10; `.scratch/coaching/final.html`.
- ADR-0008 (user-local clock), ADR-0007 (effect token for `timetable`).
