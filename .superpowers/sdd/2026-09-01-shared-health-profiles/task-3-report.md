# Task 3 report

## Files

- Added typed profile/access models and profile-aware health API calls.
- Added `HealthProfileProvider`, selector, owner access panel, and `/health/access` page.
- Added Whole Health selector/owner manage-access link and health-route provider.
- Added focused profile-context and access-panel tests; adjusted `usePeriod` mutation wrappers for the expanded API signatures.

## Verification

- `npm test -- --run src/__tests__/contexts/HealthProfileContext.test.tsx src/__tests__/components/HealthAccessPanel.test.tsx`: 3 passed.
- Related health/App regression tests: 13 passed across 6 files.
- `npm run lint`: passed.
- `npm run build`: passed (existing bundle-size warning only).
- `cd backend && uv run ruff check . && uv run ruff format .`: passed; 390 files unchanged.

## Commit

- `feat: add shared health profile controls` (this scoped Task 3 commit).

## Self-review

- URL state is confined to `/health` routes; no local storage is used.
- Shared profiles default to viewer permissions until the backend returns the member role, preventing accidental edit permission.
- Owner controls are absent for collaborators and tests cover that gate.

## Concerns

- `/api/health/profiles` only returns `id` and `name`; it does not expose a collaborator's actual role. `/api/health/access` and pending invitations also omit display names. The UI safely falls back to IDs and conservative viewer access, but Task 4 needs backend-enriched profile/access responses to enable contributor/manager actions and owner names.

## Fix round 1

- `useHealthTimeline` now keys and requests by the selected non-owner profile; Whole Health passes the selected profile ID, and the API test proves the outgoing `profile_user_id` parameter.
- `/api/health/profiles` now returns `owner`, `viewer`, `contributor`, or `manager` directly. The client preserves that role and provider tests cover contributor and manager permissions.
- Health access responses now include authorized `owner_name` and `member_name`; access/invitation UI renders those names rather than IDs. Backend tests cover profile roles and counterpart names.
- Verification: `uv run pytest tests/domains/test_health_access.py -q` (10 passed); focused frontend tests (11 passed); frontend lint/build passed; backend Ruff check/format passed (390 files unchanged).
