# Audit domain

Owns the per-user `ai_audit_logs` trail: one row per AI/assistant call recording its input summary, output, model, and any user decision or edits. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `AiAuditLog`.
- `schemas.py` — `AuditResponse`.
- `service.py` — the `audit_logs` `OwnerScopedResource` (no Effect; the write path is outside this domain) plus `list_audit_logs`.
- `router.py` — HTTP surface mounted at `/api/audit`; the fetch-or-404 route comes from `app.core.resource_router.owned_resource_router`, while the filtered list route calls the service.

## Model and invariants

- `AiAuditLog` fields: `user_id`, optional `source_id`, `action_type`, `input_summary`, `output_data` (JSON), `user_decision`, `user_edits` (JSON), `model_used`, `created_at` / `updated_at`.
- `source_id` is a foreign key to `input_sources` (legacy ingestion table).
- Reads are always user-scoped through `OwnerScopedResource`: `list` filters on `user_id` (plus optional `action_type`); `get` filters on both `id` and `user_id`.

## Endpoints (`/api/audit`)

- `GET ""` — the current user's audit logs, optional `?action_type=` filter.
- `GET /{log_id}` — one log; `404` when missing or not owned.

## Behavior and gotchas

- The write path lives outside this domain: `app/ai/audit.py::log_llm_call` inserts rows (`input_summary` truncated to 500 chars); other writers include `app/ai/day_planner.py`, `app/domains/tasks/actions.py`, the journal judge, and monthly reflections.
- `action_type` values seen in code include `assistant_capability:<name>`, `day_plan_feedback`, `judge`, and `monthly_reflection`.
- No ordering is applied to `list_audit_logs`; callers get insertion/DB order.

## Tests

- Backend: `backend/tests/test_audit.py` (router + reads). Write-path coverage lives with the callers: `test_day_planner.py`, `test_journal.py`, `test_monthly_reflections.py`, `test_task_actions.py`, `test_assistant_trust.py`.
