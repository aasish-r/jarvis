# Limitations domain

Records distinct user intents the Assistant could not fulfil because no Capability matched, auto-merging near-duplicates and counting frequency as the demand signal. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Limitation`.
- `schemas.py` — `LimitationOut`.
- `service.py` — `record_limitation` / `list_limitations` / `close_limitation`; merge-before-insert.
- `similarity.py` — deterministic local normalization and similarity (`normalize_intent`, `normalize_capability_key`, `intent_similarity`); `MERGE_THRESHOLD = 0.8`.
- `router.py` — HTTP surface, mounted at `/api/limitations`.

## Model and invariants

- `status ∈ open | closed` (default `open`); index `(user_id, status, count)`.
- There is no DB uniqueness constraint on intent; dedup is done in `record_limitation` against the user's `open` rows.
- Merge rule: matching non-null `capability_key`, OR `intent_similarity(normalized, existing) >= 0.8`. A merge increments `count` and updates `last_seen_at` instead of inserting.
- `normalized_intent` strips punctuation/stopwords; `capability_key` is canonicalized so cosmetic differences group.
- An empty intent is stored as `(unstated intent)`.

## Endpoints (`/api/limitations`)

- `GET ""?status=open` — list by frequency (`count desc`, then `last_seen_at desc`).
- `POST /{limitation_id}/close` — close a Limitation; 404 if it does not exist or belongs to another user.

Both `record_limitation` (insert or merge) and `close_limitation` declare the `limitations` Effect through `write_effect(EffectResource.limitations)`, so the client reconciles the `limitations.open` query key after an Assistant turn or a close.

## Behavior and gotchas

- Written by the Assistant two ways: the `assistant.report_limitation` Capability (`intent` + optional `capability_key`, `always_available`), and `ai/assistant.py` when the model calls an unknown tool — captured once per turn (see ADR-0002 / ADR-0003).
- `similarity.py` is deliberately local and deterministic (no embeddings API) so capture stays hermetic.
- Only `open` rows are merge targets; `list_limitations` defaults to `open`.
- `close_limitation` scopes by owner, so another user's id surfaces as not-found.

## Frontend

- `frontend/src/pages/Limitations.tsx` (route `/limitations`), `hooks/useLimitations.ts`, `api/limitations.ts`, `types/limitations.ts`.
- Effect mapping: `limitations` → `limitations.open` (`lib/effects.ts`).

## Tests

- `backend/tests/test_limitations.py`.
- Frontend: `frontend/src/__tests__/pages/Limitations.test.tsx`.
