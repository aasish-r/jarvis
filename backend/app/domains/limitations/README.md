# Limitations domain

Records distinct user intents the Assistant could not fulfil because no Capability matched, auto-merging near-duplicates and counting frequency as the demand signal. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Limitation`.
- `service.py` — `record_limitation` / `list_limitations` / `close_limitation`; merge-before-insert. `list_limitations` and `close_limitation` are the triage seams (tests, scripts, production debugging); nothing in the app calls them.
- `similarity.py` — deterministic local normalization and similarity (`normalize_intent`, `normalize_capability_key`, `intent_similarity`); `MERGE_THRESHOLD = 0.8`.

## Model and invariants

- `status ∈ open | closed` (default `open`); index `(user_id, status, count)`.
- There is no DB uniqueness constraint on intent; dedup is done in `record_limitation` against the user's `open` rows.
- Merge rule: matching non-null `capability_key`, OR `intent_similarity(normalized, existing) >= 0.8`. A merge increments `count` and updates `last_seen_at` instead of inserting.
- `normalized_intent` strips punctuation/stopwords; `capability_key` is canonicalized so cosmetic differences group.
- An empty intent is stored as `(unstated intent)`.

## No HTTP surface or UI (#550)

The data is the product's own triage queue, so it is not shown to users. #550 removed the Limitations page and dropped `GET /api/limitations` and `POST /api/limitations/{id}/close`: with the page gone nothing called them, and an unused API is one more surface to keep owner-scoped. Read the rows from the database (`/production-debug`) or through `list_limitations`. There is no `limitations` Effect either: no client query reads the data.

## Behavior and gotchas

- Written by the Assistant two ways: the `assistant.report_limitation` Capability (`intent` + optional `capability_key`), and `ai/assistant.py` when the model calls an unknown tool — captured once per turn (see ADR-0002 / ADR-0003).
- `similarity.py` is deliberately local and deterministic (no embeddings API) so capture stays hermetic.
- Only `open` rows are merge targets; `list_limitations` defaults to `open`.
- `close_limitation` scopes by owner, so another user's id raises `LookupError` like a missing one.

## Tests

- `backend/tests/test_limitations.py` — capture through a real Assistant turn (unmet request, unknown tool, `assistant.report_limitation`), merge rules, service reads, owner scoping, the absent HTTP surface, and the migration.
