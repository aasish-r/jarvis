# Guidelines domain

Owns the user's standing guidelines — short text rules (optionally "hard") with a day-of-week mask that shape planning and advice. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Guideline`.
- `schemas.py` — create/update/response models plus the `dow_mask` validator.
- `service.py` — list/get/create/update/archive; Effects.
- `router.py` — HTTP surface, mounted at `/api/guidelines`.

## Model and invariants

- A guideline's text lives in `params["text"]` and is exposed by the `text` property. New rows are always written with `kind="generic"` and `params={"kind": "generic", "text": ...}`.
- `dow_mask` is a fixed 7-character `MTWTFSS` string where `-` marks an off day; the schema validator rejects anything else.
- `is_hard` marks non-negotiable guidelines; `status` is `active | archived`.
- The legacy `kind` column is retained for pre-existing rows but is not written by create/update.
- PATCH updates are restricted to `_UPDATABLE_FIELDS` (`is_hard`, `dow_mask`, `status`), plus `text`, which rebuilds `params`.

## Endpoints (`/api/guidelines`)

- `GET ""` — list, optional `status` filter.
- `POST ""` — create from text.
- `GET/PATCH/DELETE /{guideline_id}` — read/update/archive. `DELETE` archives (sets `status="archived"`); hard delete is not exposed.

## Behavior and gotchas

- Every write emits the `guidelines` Effect.
- Create and update schemas use `extra="forbid"`; only the documented fields are accepted.
- `list_guidelines` is a locked consumer-contract signature (D-16) for later-phase reads — keep it stable.

## Frontend

- `pages/Guidelines.tsx`, `api/guidelines.ts`, `types/guidelines.ts`, `hooks/useGuidelines.ts`, `components/DowChipPicker.tsx`, `GuidelineCard.tsx`, `GuidelineModal.tsx`. The day plan's guideline progress is no longer shown on the web Planner (its rail was removed).
- Registered View Component `guidelines.list`; its actions map to `guidelines.update` / `guidelines.archive` Capabilities.

## Tests

- Backend: `backend/tests/domains/test_guidelines.py`, `test_generic_guidelines.py`; `backend/tests/test_capabilities_guidelines.py`.
- Frontend: `frontend/src/__tests__/Guidelines.test.tsx`, `viewComponents/GuidelineListView.test.tsx`.
