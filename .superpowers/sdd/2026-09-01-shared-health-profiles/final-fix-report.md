# Final review fixes

- Shared manager occurrence PATCH responses now use the existing shared serializer, excluding journal-source fields and attachments.
- Visit Brief links retain `profile`, and the shared route keeps that profile in create requests.
- Shared-profile 404s during quick log, occurrence edit/delete, and Visit Brief saves show `Access changed. Choose another profile.` without clearing drafts.
- The shared-health migration now has a populated-row backfill, non-null foreign-key, downgrade-preflight, and successful-safe-downgrade test.

Verification on 2026-09-02:

- `backend: uv run pytest tests/domains/test_health_access.py::test_shared_health_hides_excluded_occurrence_and_brief_data tests/domains/test_health_migration.py::test_shared_health_migration_backfills_and_blocks_unsafe_downgrade -q` — 2 passed.
- `frontend: npm test -- --run src/__tests__/pages/WholeHealth.test.tsx src/__tests__/components/HealthIssuesTab.test.tsx src/__tests__/components/HealthQuickLog.test.tsx src/__tests__/components/HealthOccurrenceEditor.test.tsx src/__tests__/pages/HealthVisitBrief.test.tsx` — 28 passed.
- `backend: uv run ruff check . && uv run ruff format .` — passed.
- `frontend: npm run lint` — passed.
