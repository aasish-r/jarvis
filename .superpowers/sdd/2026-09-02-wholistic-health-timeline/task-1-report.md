# Task 1 report

## RED

Added direct authorization tests for the default `none` grant and the viewer/contributor/manager period-role matrix, then ran:

```text
cd backend && uv run pytest tests/domains/test_health_access.py tests/domains/test_health_migration.py -v
```

The first run failed during collection with `ImportError: cannot import name 'resolve_period_profile'`, proving the contract was absent.

## GREEN

Implemented the period grant model/access/API contract and migration, then ran the same focused command:

```text
16 passed in 4.20s
```

Required lint commands:

```text
cd backend && uv run ruff check . && uv run ruff format .
# All checks passed! / 2 files reformatted
cd frontend && npm run lint
# eslint src/ (passed)
```

## Changed files

- `backend/app/domains/health/models.py`: period grant role and cycle/bleed author columns; no author field on `HealthIssueMerge`.
- `backend/app/domains/health/access.py`: period action matrix, resolver, role setter, grant/API propagation, profile listing data.
- `backend/app/domains/health/schemas.py`: period role contract fields.
- `backend/app/domains/health/access_router.py`: invite/update/access/profile serialization.
- `backend/alembic/versions/2026_09_02_period_access_grants.py`: SQLite-safe upgrade/backfill and guarded downgrade.
- `backend/tests/domains/test_health_access.py`: authorization and wire-contract tests.
- `backend/tests/domains/test_health_migration.py`: author-column backfill/FK/downgrade coverage.

## Self-review

- Owners bypass period grants; non-owners must pass ordinary health `view` and the independent period action.
- Revoked and pending grants are excluded by the existing active-grant boundary.
- Reinvites reset period access to the explicit payload value, defaulting to `none`.
- Existing role-only PATCH requests preserve the existing period role; period role is changed when supplied.
- Migration backfills both period author columns before making them non-null and adding FKs.

## Concerns

The model default for `recorded_by_user_id` is compatibility-only and copies `user_id`; Task 2 must pass the acting user explicitly for shared writes. The existing period routes remain owner-only by design and are Task 2 scope.

## Review fix

The downgrade guard now rejects every non-`none` period grant, including revoked grants. Added migration coverage that marks a non-none grant revoked and proves downgrade still raises the guard error.

Covering checks:

```text
cd backend && uv run pytest tests/domains/test_health_access.py tests/domains/test_health_migration.py -v
16 passed in 4.22s
cd backend && uv run ruff check . && uv run ruff format .
All checks passed! / 1 file reformatted
cd frontend && npm run lint
eslint src/ (passed)
```
