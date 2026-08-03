# Plan: weekday work priority

1. Add a pure parser/validator beside `backend/app/domains/planner/validator.py` for the narrow “hours/minutes on work” text guideline, dynamically using its parsed duration (never a fixed 240-minute constant), with unit tests for weekday shortfall and all work block types.
2. In `backend/app/ai/day_planner.py`, put the parsed weekday work target, work-first ordering, and priority-1/due exception into the planner prompt. Feed a deterministic work-duration shortfall into one existing corrective retry; append a soft warning only if the final proposal is still short, before the generic LLM audit.
3. Keep the existing proposal warning rendering; add a focused frontend test only if the warning is not already displayed.
4. Run focused tests, backend Ruff check/format, frontend lint, relevant frontend typecheck, and browser-check the Planner proposal path. Commit only these files and monitor the exact pushed SHA’s CI/deploy.
