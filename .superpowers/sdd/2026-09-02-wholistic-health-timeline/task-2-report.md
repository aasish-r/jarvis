# Task 2 report

## RED

Added shared period authorization and mixed-timeline contract tests, then ran:

```text
cd backend && uv run pytest tests/domains/test_health_periods.py tests/domains/test_health_occurrences.py tests/domains/test_health_access.py -v
```

The contract tests failed as expected: shared contributor cycle creation returned 404 from the owner-only period route, and the timeline returned only occurrence items without a period item. The pre-existing tests passed around those two failures.

## GREEN

Implemented period authorization, immutable period authorship, mixed timeline composition/status filtering, and independent period redaction. Focused verification:

```text
cd backend && uv run pytest tests/domains/test_health_periods.py tests/domains/test_health_occurrences.py tests/domains/test_health_access.py tests/domains/test_health_merges.py -v
54 passed, 2 warnings
```

Required linters:

```text
cd backend && uv run ruff check . && uv run ruff format .
All checks passed! / 390 files left unchanged
cd frontend && npm run lint
eslint src/ (passed)
```

## Files changed

- `backend/app/domains/health/period_router.py`: period profile authorization, owner scoping, manager-only corrections/deletes, and safe author responses.
- `backend/app/domains/health/periods.py`: actor attribution on new rows, existing-record lookup, and explicit author-enriched responses.
- `backend/app/domains/health/schemas.py`: discriminated occurrence/period timeline items and period author fields.
- `backend/app/domains/health/occurrences.py`: open/resolved filtering, cycle spans, flow summaries, labels, and chronological sorting.
- `backend/app/domains/health/occurrence_router.py`: independent period capability fallback for timeline, issue lists/details.
- `backend/app/domains/health/merge_router.py`: period-overlap capability separate from general merge access.
- `backend/app/domains/health/briefs.py`, `brief_router.py`: period timing separated from owner-only excerpts/images.
- `backend/tests/domains/test_health_periods.py`: shared period role, authorship, correction/delete, and context/list coverage.
- `backend/tests/domains/test_health_occurrences.py`: mixed timeline and default open-status coverage.
- `backend/tests/domains/test_health_access.py`: period-view timing/overlap with journal/attachment masking.
- `.superpowers/sdd/2026-09-02-wholistic-health-timeline/task-2-report.md`: this report.

## Self-review

- Period endpoint denials remain non-disclosing 404s; timeline/issue/merge/brief routes first authorize general health and then fall back to occurrence-only or masked period data when period access is `none`.
- Shared period writes always use the resolved owner as `user_id` and the actor as `recorded_by_user_id`; updates do not replace the original author.
- Contributors can create period rows and close an open cycle; managers alone can correct ended rows or delete rows.
- Period permission does not restore journal excerpts, source identifiers, attachments, or images.
- No frontend files, migration files, or `.secrets.baseline` changes were made.

## Concerns

- The timeline span `flow_summary` is a deterministic comma-separated list of distinct recorded flow values in date order; no clinical interpretation is introduced.
- Existing deprecation warnings for FastAPI's `HTTP_422_UNPROCESSABLE_ENTITY` remain outside this task's scope.
