# Cycle health context implementation plan

Source design: `docs/superpowers/specs/2026-08-02-cycle-health-context-design.md`

## 1. Cycle model and calculation

- Add the `menstrual_cycles` model and Alembic migration in `backend/app/domains/health/models.py` and `backend/alembic/versions/`.
- Extend `backend/app/domains/health/schemas.py` with cycle commands/responses and range-context types.
- Extend `backend/app/domains/health/periods.py` with owned CRUD, overlap validation, median-of-last-six interval calculation, and direct date-relative display context.
- Cover no-history/building, two-start estimate, corrections, overlapping ranges, and user isolation in `backend/tests/domains/test_health_periods.py`.

## 2. Health API and read-model integration

- Add cycle operations and range-context route(s) to `backend/app/domains/health/period_router.py`; retain the female-profile and past/current-date guard.
- Extend `backend/app/domains/health/occurrences.py` and `occurrence_router.py` timeline output with shared cycle context, then update `HealthTimelineItem` schemas.
- Update `backend/app/domains/health/briefs.py` so the existing default-on `include_period_overlap` switch produces a **Cycle timing** section for physical/combined briefs. Preserve the stored field for existing briefs; change only its presentation and generated content.
- Add focused API/brief/timeline tests in `backend/tests/domains/test_health_api.py`, `test_health_briefs.py`, and `test_health_periods.py`.

## 3. Period capture and Whole Health UI

- Extend `frontend/src/types/health.ts`, `frontend/src/api/health.ts`, and hooks beside `frontend/src/hooks/usePeriod.ts` for cycle/context data.
- Update `frontend/src/components/PeriodTab.tsx` to render confirmed versus estimated context, explicit start/end actions, optional quick picks, and retry-safe save feedback. Reuse `createHealthOccurrence` rather than a second issue API.
- Update `frontend/src/pages/WholeHealth.tsx` to render the approved compact range card and direct date-relative timeline metadata.
- Rename the Visit Brief builder’s visible option in `frontend/src/components/VisitBriefBuilder.tsx` to **Include cycle timing**, retaining the existing payload field.
- Update `PeriodTab`, `WholeHealth`, and `HealthVisitBrief`/`VisitBriefBuilder` tests; add mobile and desktop browser checks for `/fitness?tab=period`, `/health`, and `/health/visit-brief?domain=combined` after login.

## 4. Validation and release

- Run focused backend and frontend tests, then `cd backend && uv run ruff check . && uv run ruff format .`, `cd frontend && npm run lint`, relevant typecheck/build, and authenticated browser checks.
- Commit only cycle-health files, push, identify the Actions run for the exact SHA, and report CI and deployment separately.
