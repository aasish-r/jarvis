# Assistant actions domain

Owns the persisted record of what the Assistant did on the user's behalf: destructive Capabilities staged for explicit confirmation (`PendingAction`) and reversible writes with their undo recipe (`AssistantAction`). This generalizes the older Telegram pending-action pattern for the Conversation. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `PendingAction` (a staged destructive Capability) and `AssistantAction` (an applied reversible write).
- `service.py` — persistence and state transitions for both records; no HTTP surface of its own.

## Model and invariants

- `PendingAction` stores `capability_name` + typed `params`, a human `summary`, optional `conversation_id`, and an `expires_at` deadline.
- `PendingAction.items` carries the affected records as `[{"id", "label"}]` for the confirmation card's itemized list (mockup B4), defaulting to `[]`; a preview that names no items stages and renders exactly as before.
- TTL defaults to 3600s (`PENDING_ACTION_TTL_SECONDS`). `get_active_pending` treats a naive `expires_at` as UTC and returns `None` once expired.
- `consume_pending(db, pending_id=, resolution=)` is the atomic gate: `PendingAction` is bound to the shared `PendingStore` (`app/core/pending.py`), whose `consume` sets the row's `resolution` (`approved` | `rejected`) and returns it only if it is still open and unexpired, and exactly one caller wins — `None` on a race, expiry or a second answer.
- **Answered rows stay** (#549 review). `resolution` is `NULL` while a row is open (or once it expires unanswered); `get_active_pending` returns only open, unexpired rows. Whoever staged the row reads how it ended from the row itself: a journal note's `resolved` / `declined` comes from its own `PendingAction.resolution`, never from later activity. Migration `2026_11_28_pending_action_resolution`; its downgrade deletes answered rows, since the old code reads any unexpired row as open.
- `AssistantAction` stores `capability_name` + `params`, optional `undo_capability_name` / `undo_params`, and `status` (`applied | undone`). `message_id` optionally links it to the Conversation marker that lets the user undo it.
- An action is undoable only when `status == "applied"` and `undo_capability_name` is set.
- `list_actions_for_messages` groups actions by `message_id` in `created_at` order.

## Behavior and gotchas

- No router. Writes come from `app/ai/trust.py` (`create_pending`, `record_action`); the `conversation` router reads and mutates rows (`list_actions_for_messages`, `consume_pending`, `get_action`, `mark_undone`).
- `get_pending` / `get_action` do **not** scope by `user_id`; callers (the Conversation router) enforce ownership.

## Tests

- Backend: `backend/tests/test_assistant_trust.py`, `backend/tests/test_pane_actions.py`, `backend/tests/test_settings_capabilities.py`.
