# Final access grant fix

- Serialized Health/Period role changes per grant by disabling both selects until the update and access refresh complete.
- Locking is tracked per grant, so concurrent updates to different grants remain independent.
- Made `updateHealthAccessRole` period role optional and omitted `period_role` when unspecified.
- Added focused UI and API coverage.

Checks:

- Focused Vitest: 9 passed
- Frontend lint: passed
- Frontend build: passed (existing chunk-size warning)
- Backend Ruff check/format: passed

Commit: `fix: serialize health access grants`
