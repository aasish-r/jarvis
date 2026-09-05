# Health Connect cycle context and Physical imports implementation plan

**Spec:** `docs/product/specs/2026-09-04-health-connect-cycle-context-design.md`  
**Mockup:** `docs/product/mockups/2026-09-04-health-connect-context-mockup.html`

## Goal

Replace Jarvis's manual period and bleed-day capture with Android Health Connect imports for menstrual periods, steps, and workouts. Keep periods as permission-gated, factual context beside—not inside—the Wholistic Health concern feed; show imported activity alongside manual Physical data without merging either source.

## Decisions and constraints

- Reuse the existing paired Android device token and `/api/wellbeing/exchange` flow for the Android-only sync plane. It already binds a device to one user; no Health Connect credentials or second account-linking system are needed.
- Keep `menstrual_cycles` as the recorded-period table, adding immutable Health Connect source fields. Drop `menstrual_bleed_days`: individual flow days are no longer a supported product concept.
- Add only two new backend tables: one per-user Health Connect connection/cursor row and one per-user/date aggregate for imported steps. Imported workouts extend `physical_fitness_logs` so existing Physical dashboard, charts, and manual workouts retain their single model.
- The sync payload is a complete normalized batch for a cursor/version. Validate the whole payload before any write; then upsert by `(user_id, source_record_id)` for period/workout and `(user_id, date, source_kind)` for steps. A failed request cannot partially replace history.
- A period-access denial continues to be a 404 to shared viewers. It must suppress the cycle rail, range estimates, rail date-distance cues, and any brief overlap/cycle content—not merely hide the rail in React.
- The web-side empty-state action explains that Health Connect is connected from Jarvis Android; it does not add a web OAuth flow or a manual fallback.
- Android supports API 26 today, but Health Connect needs Android 9+ and availability checks. Add the official Health Connect client dependency and only schedule background reads after the separate platform background-read permission is granted. The foreground/manual sync remains available with the three ordinary read grants.

## API and data contracts

### Persistence

- `menstrual_cycles`: retain `id`, `user_id`, `start_date`, `end_date`, timestamps; replace manual-author semantics with `source_kind='health_connect'`, non-null immutable `source_record_id`, optional `source_app_package`, optional source label, and `imported_at`. Replace the old `(user_id, start_date)` uniqueness with `(user_id, source_kind, source_record_id)`; overlapping records are allowed.
- `physical_fitness_logs`: add nullable source metadata for imported workouts (`source_kind`, `source_record_id`, source app/package label, `imported_at`, and source start time). A partial unique index/constraint makes a Health Connect record id unique per user while manual rows stay unchanged. Imported rows are `confirmed`, preserve supplied type/duration/activity calories, and are never written by the existing manual edit/delete endpoints.
- `health_connect_connections`: `user_id` unique, connection/disconnection timestamps, last-successful-sync timestamp, and opaque sync cursor/version. It records status only; it does not store any platform credential.
- `health_connect_daily_activity`: `user_id`, local activity `date`, `source_kind`, `step_count`, source label/package, imported timestamp, with one aggregate per user/date/source.
- The release migration deletes all old cycles and bleed-day rows before applying the new non-manual constraints, drops `menstrual_bleed_days`, and refuses downgrade after Health Connect data exists. It does not touch manual `physical_fitness_logs`.

### Android sync endpoint

- Add a device-token-authenticated `POST /api/health-connect/sync` alongside the existing wellbeing device plane. Its JSON body contains `cursor`, `periods`, `workouts`, and daily `steps`; every period/workout includes the stable Health Connect record ID and source label/package.
- Reject invalid cursor/version, unknown source, blank/duplicate IDs, dates/times outside bounds, inverted period/workout intervals, negative or excessive steps/calories/duration, and a record ID already owned by another user. Do not accept food or nutrition fields.
- On success, atomically upsert only `health_connect` rows, update connection state/cursor/last-success, and return category counts plus the next cursor. Disconnect is a device-authenticated status update that stops subsequent uploads without deleting imported rows.
- Add JWT-authenticated read endpoints for connection status, cycle-rail data, and Physical dashboard data. Do not expose a period-write endpoint. The existing dashboard response gains daily imported steps and source-labelled workout fields rather than introducing another Physical page request.

### Cycle read model

- Replace the manual `CycleRangeContext`/period timeline union with a rail-specific response: recorded intervals intersecting the selected range, optional estimated start/window, optional factual `estimated_start_passed_by_days`, and non-overlap concern date-distance cues.
- Calculate estimates from the latest up to seven imported recorded starts. The median interval gives expected start; median recorded duration gives the end of the dashed window. With fewer than two starts there is no estimate; with no duration history, return an expected-start marker only.
- Coalesce overlapping imported periods for rail geometry only, preserving the underlying source records. On a newly recorded interval, omit/supersede any conflicting estimate visually. For a concern that does not overlap a shown period, calculate one factual rail cue such as `2 days before estimated period`; for an overlap, show no redundant cue. Never make a causal, diagnostic, fertility, or prediction claim.

## Delivery tasks

### 1. Replace manual period storage and create the Health Connect import boundary

**Files:**
- Modify: `backend/app/domains/health/models.py`, `backend/app/domains/health/schemas.py`, `backend/app/domains/health/periods.py`, `backend/app/domains/health/occurrences.py`, `backend/app/domains/health/occurrence_router.py`, `backend/app/domains/health/briefs.py`, `backend/app/domains/health/brief_router.py`, `backend/app/domains/fitness/models.py`, `backend/app/domains/fitness/dashboard.py`, `backend/app/domains/fitness/router.py`, `backend/alembic/env.py`
- Remove: `backend/app/domains/health/period_router.py`
- Create: `backend/app/domains/health_connect/{__init__,models,schemas,service,router}.py`, `backend/alembic/versions/2026_09_04_health_connect_imports.py`
- Modify/remove focused tests: `backend/tests/domains/test_health_periods.py`, `test_health_occurrences.py`, `test_health_briefs.py`, `test_health_migration.py`, `test_fitness_integration.py`
- Create: `backend/tests/domains/test_health_connect.py`

1. Write failing tests for schema migration cleanup, device-token auth, all-or-nothing malformed batches, idempotent replay, cross-user source-ID rejection, disconnect/history retention, manual-workout preservation, step replacement, and period-role privacy.
2. Add the two new tables, source metadata, source-only interval/estimate functions, and migration. Delete legacy cycles/bleed rows in the upgrade, then drop their manual structures and routes rather than retaining dormant compatibility code.
3. Implement the narrow Health Connect service and device-token router. Reuse `get_device_from_token`; scope every query/write to `device.user_id`; validate the complete payload before its nested transaction; only upsert Health Connect rows.
4. Move all remaining health reads that depended on bleed days to recorded imported intervals or remove them where no longer product-visible. Preserve permission checks in issue details, visit briefs, merge candidates, and the timeline response; do not return a cycle field for a concern card.
5. Extend the existing Physical dashboard serialiser with daily steps and immutable source-labelled workout fields. Make imported workouts non-editable/non-deletable at the existing manual endpoints.

**Checks:** `cd backend && uv run pytest tests/domains/test_health_connect.py tests/domains/test_health_occurrences.py tests/domains/test_health_briefs.py tests/domains/test_health_migration.py tests/test_fitness_integration.py -v`

**Commit:** `feat: import Health Connect cycle and activity data`

### 2. Remove manual period client contracts and render the factual cycle rail

**Files:**
- Modify: `frontend/src/{api/health.ts,types/health.ts}`, `frontend/src/hooks/useHealthTimeline.ts`, `frontend/src/contexts/HealthProfileContext.tsx`, `frontend/src/pages/{WholeHealth,Fitness}.tsx`, `frontend/src/components/DayWorkoutsList.tsx`
- Remove: `frontend/src/{hooks/usePeriod.ts,components/PeriodTab.tsx}` and their tests
- Create: `frontend/src/{api/healthConnect.ts,hooks/useHealthConnect.ts,components/CycleContextRail.tsx}`
- Modify tests: `frontend/src/__tests__/api/health.test.ts`, `frontend/src/__tests__/pages/{WholeHealth,Fitness}.test.tsx`, `frontend/src/__tests__/components/DayWorkoutsList.test.tsx`, `frontend/src/__tests__/contexts/HealthProfileContext.test.tsx`
- Remove: `frontend/src/__tests__/components/PeriodTab.test.tsx`

1. Write failing tests for the empty connection state, recorded line, dashed estimate/window, expected-start-only marker, late factual message, non-overlap date-distance cue, desktop rail/mobile below-feed layout, and a period-role-none response containing neither rail nor rail context.
2. Remove `BleedDay`, manual cycle methods, `usePeriod`, the period editor/button, and period timeline cards from types, API, hooks, and Whole Health. Keep concern feed filtering/archive behavior unchanged, with no cycle text inside concern cards.
3. Add the rail query keyed by selected profile and date range. Render it as the mockup specifies: concern feed remains only physical/mental cards; a full-height desktop right rail aligns labels/lines to date position; mobile places the rail below. Render a date-distance cue in the rail only when an issue does not overlap a displayed period; use neutral recorded/estimated wording and do not display a period source label.
4. Use `canViewPeriod` as a presentation guard only after the backend already excludes cycle data. For no access, omit the component and all rail data. For authorized users with no data, show the quiet Android connection guidance; for sync/revocation errors, show a retry-safe factual status.
5. Render imported daily steps in the existing Physical dashboard and source badges for imported workouts. Preserve manual workout controls; hide edit/delete controls for imported rows. Do not add food UI or nutrition imports.

**Checks:** `cd frontend && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm test -- --run src/__tests__/pages/WholeHealth.test.tsx src/__tests__/pages/Fitness.test.tsx src/__tests__/components/DayWorkoutsList.test.tsx src/__tests__/api/health.test.ts src/__tests__/contexts/HealthProfileContext.test.tsx`

**Commit:** `feat: show Health Connect cycle context`

### 3. Connect the existing Android client to Health Connect

**Files:**
- Modify: `mobile/android-wellbeing-app/{build.gradle,AndroidManifest.xml,README.md}`, `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/{MainActivity,TodayApi,WellbeingSyncJobService}.java`, `mobile/android-wellbeing-app/tests/MainActivityUiStateTest.java`
- Create: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/{HealthConnectSync,HealthConnectApi,PermissionsRationaleActivity}.java`, focused Java self-check(s) under `mobile/android-wellbeing-app/tests/`

1. Add only the Health Connect client dependency and manifest declarations for `READ_MENSTRUATION`, `READ_STEPS`, and `READ_EXERCISE`, plus the platform-required rationale activity/alias and package availability query. Do not request any nutrition permission.
2. Add a compact Health Connect card after pairing: availability state, the exact three-category connection summary, connect/reconnect action, last sync/status, and disconnect. Keep the established warm native styling and make unavailable/revoked states actionable without pretending a sync occurred.
3. Implement permission checks before every read. Read menstrual and exercise records with stable metadata IDs; aggregate steps per local day; normalize only the accepted fields; upload through the new endpoint. Persist the returned cursor only after a successful response.
4. Keep the existing wellbeing usage sync untouched. Health Connect manual sync runs after pairing; the periodic job includes Health Connect only when the background-read grant and feature are available. Permission revocation skips that category and reports a retryable state; disconnect cancels Health Connect work/future uploads but leaves server history.
5. Add smallest runnable Java checks for requested category set, stable payload normalization, sync-state transitions, and no background scheduling without the background-read grant.

**Checks:** `cd mobile/android-wellbeing-app && ./build.sh && ./qa.sh`, plus the focused Java self-checks.

**Commit:** `feat: sync Health Connect from Android`

### 4. Cross-layer verification and release evidence

1. Run the focused backend suite from Task 1, then `cd backend && uv run ruff check . && uv run ruff format .`.
2. Run the focused frontend suite from Task 2, then `cd frontend && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm run lint && /Users/arampalli/.nvm/versions/node/v20.20.2/bin/npm run build`.
3. Use the repo-local `local-browser-testing` workflow with checkout-owned authenticated servers. Check `/health` populated, no-data, estimate-without-duration, late, shared viewer with `period_role=none`, shared viewer with period access, desktop, and mobile; check `/fitness` manual and imported workouts plus daily steps. Capture console/network errors and the adjacent route.
4. On Android, verify initial connection permission list contains only periods, steps, and workouts; manual sync/replay; revoked one-category behavior; background grant behavior; disconnect/history retention; and Health Connect-unavailable state. A build/install/launch is not visual proof—capture the relevant visible states.
5. Commit only integration fixes, push the exact SHA, inspect the replacement Actions run, and separately report committed, pushed, CI-passed, deployed, and live-verified evidence.

**Commit:** `fix: verify Health Connect cycle imports`

## Acceptance coverage

| Requirement | Covered by |
| --- | --- |
| No period concerns/manual controls; permission-gated factual rail | Tasks 1–2, browser privacy matrix |
| Recorded, estimated, late, and source-only estimation behavior | Task 1 service tests; Task 2 component tests |
| Legacy period/bleed history removed; no manual endpoint | migration/API regression tests |
| Android three-category connection, idempotent sync, disconnect retention | Task 1 API tests; Task 3 device checks |
| Imported steps/workouts beside untouched manual workouts; no food | dashboard/client tests; Android permission/payload checks |
| Shared-profile, mobile/desktop, error/revocation states | Task 1 permission tests; Task 2 and Task 4 browser checks |

## Deliberately excluded

- No generic connector framework, Health Connect credential storage, web OAuth, food import, Apple/Google Fit/Fitbit integration, manual fallback, reminder/notification flow, or manual/imported workout reconciliation.
- No medical causality, diagnosis, treatment, fertility, ovulation, pregnancy, or prediction language.
