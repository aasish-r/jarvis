Task 1 report: backend day-wide wellbeing payload

Implemented
- Added `PlannerDayTotals`, `PlannerDaySegment`, and `PlannerDayWellbeing` to `backend/app/domains/wellbeing/schemas.py`.
- Added `planner_day_wellbeing(...)` to `backend/app/domains/wellbeing/service.py`.
- Reused the existing source-label normalization rule from the reality overlay: domain first, then app package, all lowercased.
- Built planner-day segments from raw wellbeing events so the helper works even when rollups have not been recomputed yet.
- Kept the existing wellbeing service boundary intact and left planner schemas and frontend files untouched.
- Added backend tests for:
  - segment/totals payload shape and values
  - focus overlap
  - merged top distractions for youtube
  - future-day empty payload behavior

Tests run
- `cd backend && venv/bin/pytest tests/domains/test_reality_overlay.py -q`
- `cd backend && uv run ruff check . && uv run ruff format .`
- `cd frontend && npm run lint`

Files changed
- `backend/app/domains/wellbeing/schemas.py`
- `backend/app/domains/wellbeing/service.py`
- `backend/tests/domains/test_reality_overlay.py`

Commit
- `df13113` - `feat: add planner day wellbeing payload`

Concerns
- None currently. The helper uses raw events for the day payload and falls back to summary data when available, which keeps it working before rollups exist and should remain compatible once the planner consumes it later.
