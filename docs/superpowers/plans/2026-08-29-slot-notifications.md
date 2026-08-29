# Slot notifications and focus check-ins — Build plan

**Design:** `docs/superpowers/specs/2026-08-29-slot-notifications-design.md`  
**Mockup:** `docs/superpowers/mockups/2026-08-28-slot-notifications-mockup.html`

## 1. Planner state and notification scheduling

Files: `backend/app/domains/planner/{models,schemas,service,router}.py`, `backend/alembic/versions/*`, `backend/app/domains/notifications/service.py`, focused planner/notification tests.

- Add `snooze_count` and optional cancellation reason to `TimeBlock` with a backwards-safe migration.
- Centralize scheduling in one planner helper called by create, update, delete/cancel, and snooze. It upserts `slot_lead`, `slot_start`, and (focus only) `focus_checkin` rows by slot id; it never sends during an edit.
- Add explicit snooze/cancel actions. Snooze shifts both timestamps by 10 minutes, retains duration, allows overlap, increments the count, and after three returns the non-blocking Cancel/replan recommendation. Cancel suppresses all pending rows.
- Add user-authenticated and wellbeing-device-token action routes. The device Today read is scoped to the device owner and returns only today's basic slot fields.

Checks: unit tests for lead/start/end times, late-created slots, edit rescheduling, focus-only check-ins, cancellation/deletion, three-snooze advisory, cross-user/device rejection, and optional blank feedback.

## 2. Dispatch payloads and Web Push actions

Files: `backend/app/domains/notifications/{service,dispatch,channels/*}.py`, `frontend/public/sw.js`, `frontend/src/api/*`, `frontend/src/pages/Planner.tsx`, `frontend/src/components/*`, focused Vitest/pytest tests.

- Extend the existing payload contract with action/deep-link data while retaining weekly and Journal notifications unchanged.
- Render Snooze and Cancel actions in the service worker. They open a signed-in Planner deep link containing the slot and requested action; Planner executes it through the normal authenticated API and presents stale-action feedback safely.
- Reuse a compact Planner popover for the focus check-in. Simplify `SessionFeedbackForm` so both ratings and the note may be empty, with no Done/Missed selection for this flow. Preserve the existing direct session-resolution route for historical/manual use where practical.

Checks: payload compatibility, service-worker action URL routing, action mutation success/failure, blank and rated feedback saves, and Planner deep-link/popover state.

## 3. Minimal Android Today and notification actions

Files: `mobile/android-wellbeing-app/src/com/jarvis/wellbeing/{MainActivity,JarvisMessagingService}.java`, new small API client/receiver/activity classes only if needed, `AndroidManifest.xml`, Android unit tests and `qa.sh`.

- Add a Today section using existing activity styling: time, title, type, plus Snooze/Cancel only for the actionable current/upcoming slot. Do not add editing or multi-day navigation.
- Parse FCM action data, render Snooze/Cancel actions, and call the device-scoped endpoints with the stored device token. Notification/body taps open the relevant Today slot or compact focus check-in.
- Add a minimal feedback view with two unselected 1–5 rows, an optional note, Save, and Close. Close performs no write.

Checks: Java tests for notification payload/action mapping and Today state; build/install with `./qa.sh`; device/emulator check for permission, lead/start actions, cancelled alert suppression, and focus feedback.

## 4. Verification and release

- Backend focused tests, then `cd backend && uv run ruff check . && uv run ruff format .`.
- Frontend focused tests, typecheck/build as applicable, then `cd frontend && npm run lint`.
- Authenticated local browser check: permission enrollment, lead/start action deep links, Snooze overlap, Cancel, focus check-in blank/rated save, and adjacent Planner route.
- Android emulator/device QA using the existing script; verify FCM with configured credentials separately from local unit/build evidence.
- Commit only scoped files, push, inspect the exact new-SHA CI run, and report CI/deploy/browser/device evidence separately.
