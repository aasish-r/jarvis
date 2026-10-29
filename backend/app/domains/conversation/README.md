# Conversation domain

Owns the Conversation: the persistent thread of user and assistant turns that is the product's primary interface, plus the routes that execute the Assistant's Capabilities and confirm, approve, or undo them. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Conversation`, `Message`.
- `schemas.py` — wire models (`ConversationOut`, `MessageOut`, `ActionOut`, turn/invoke requests).
- `service.py` — active-Conversation lifecycle and message persistence, including the coaching seed helper (`seed_coaching_message`) and the Panel-Set helpers: `latest_view_bearing_message` / `active_view_references` (the newest view-bearing assistant message is the one whose View References are on screen) and `find_active_view_reference` (one component in that active set, with its message). Both the seed route's idempotency and the review write Capabilities' "this"/"it" resolution use them, so the server cannot act on a Pane the web shell no longer shows.
- `auth.py` — `get_conversation_user`: accepts a user JWT or a paired wellbeing device token (ADR-0029); delegates to the shared `app.core.auth.dependencies.get_user_from_jwt_or_device`.
- `router.py` — HTTP surface mounted at `/api/conversation`.

## Model and invariants

- `Conversation.status` defaults to `active`; the partial unique index `uq_conversations_active_user` enforces at most one active Conversation per user.
- `Message` stores `role`, `content`, `view_references` (opaque JSON persisted so View References survive a reload), and `attachments` (opaque JSON rows `{"media_type", "data"}` for images sent on a user turn, #147), and uses a Python microsecond `created_at` default because ordering is part of the contract.
- `list_messages` orders by `created_at, id`. `get_or_create_active` handles the create race by rolling back and taking the winner's row.
- A read must not create a Conversation: `GET ""` uses `get_active` only, so creation happens on the first turn or invoke.
- `clear_conversation` archives every active Conversation and starts a fresh one. A duplicate clear that loses the fresh-row insert race rolls back and returns the winner's Conversation (same pattern as `get_or_create_active`), so concurrent clears both succeed with exactly one active row; the rollback expires loaded instances, so `POST /clear` resolves `current_user.id` before clearing.

## Endpoints (`/api/conversation`)

- `GET ""` — active Conversation with messages and their recorded actions, plus the user's pending bell suggestions; returns an empty shell when none exists.
- `POST /clear` — archive active Conversations and start a fresh one.
- `POST /turn` — SSE stream of one turn; events are `thinking | token | reset | view | confirmation | done | error`, followed by `data_changed` carrying Effects. The JSON body is `{message, attachment?}`; `attachment` is an optional `{media_type, data}` image (base64, no data-URL prefix) persisted on the user message so it renders in the transcript (#147). A turn without `attachment` is unchanged.
- `POST /session-resolution` — seed a session-resolution Pane for a slot, used by Android's `focus_checkin` tap (idempotent per slot). Web's check-in tap scrolls to and highlights the block in the Planner instead since #209; the block's own tick/cancel gestures are the resolution.
- `POST /suggestions/{suggestion_id}/open` — open a bell suggestion for review in the rail: appends one assistant message carrying the `suggestions.review` Pane (a full suggestion snapshot) so the user can chat about it and edit it in the Side Panel. 404 for unknown/foreign/retired rows, 409 `already_resolved`, 409 `open_a_check_back` (check-backs keep their own seed), 409 `expired` (expired coaching items). Idempotent while that suggestion is the latest review reference (re-taps return the existing message id with a freshly rendered snapshot); no commit-time marker and no `EffectResource` — the Conversation cache is client-owned.
- `POST /coaching/check-backs/{suggestion_id}/seed` — open a coaching check-back (#179): appends the coach's persisted question to the active Conversation and leaves the bell item pending. User-initiated by definition (the bell only pulls), idempotent while the question is the last message; `404` unknown, `409` wrong type / already resolved / expired / task no longer open. No LLM, no View Component, no notification.
- `POST /actions/invoke` — invoke a View Component action's allowlisted Capability through the trust spine.
- `POST /pending-actions/{pending_id}/approve` and `/reject` — resolve a staged destructive action **or** a bell suggestion (see below).
- `POST /actions/{action_id}/undo` — reverse an applied action.

## Auth (ADR-0029)

- Every route below accepts **either** a user JWT **or** a paired wellbeing device token (`{device_id}.{secret}`), via `auth.py::get_conversation_user`.
- Per #142, the Android bell reads its pending suggestions off `GET ""` (`pending_suggestions`) and resolves them through `POST /pending-actions/{id}/approve|reject`, because the Conversation API is the only device-token-reachable surface. Both are scoped to the resolved user (`device.user_id` or JWT `user.id`).
- The JWT path is tried first and **never falls back**: a well-formed, unexpired JWT with a deleted user or a password changed after `iat` keeps its specific `"User not found"` / `"Password changed, please log in again"` error rather than being masked as a device failure.
- Only a non-JWT credential (wrong signature, expired, or `device_id.secret`) is verified as a device token; the resolved `device.user_id` supplies the `User`. Device failures return the generic `"Invalid token"` and their reason is logged server-side.
- An absent or non-bearer `Authorization` header still yields `401 {"detail":"Not authenticated"}` with `WWW-Authenticate` (core `HTTPBearer`), unchanged.

## Behavior and gotchas

- `/turn` persists the turn before the client learns about its Effects; because SSE cannot carry the `X-Data-Effects` header, declared Effects ride a `data_changed` event after commit.
- `/turn` emits an SSE comment frame (`: keep-alive`, `router.TURN_HEARTBEAT_SECONDS` = 5s) whenever the model is silent for longer than that interval, so a client with a short idle read timeout (Android OkHttp's 10s) never aborts a long Assistant step; comment frames are not events, so both clients ignore them.
- An attached image is stored on the user `Message` (`attachments`) and re-attached to the model payload by `app/ai/assistant.py::_to_chat_messages` as a base64 `image_url` part, so a vision-capable model can use it without a separate upload path (#147).
- The turn loop lives in `app/ai/assistant.py::stream_turn`; its cross-cutting decisions are named policies (`ClaimCorrection`, `LimitationCapture`, `ViewDedup`, ADR-0015) and relative times are grounded with the user-local clock (`app/core/time.py`, ADR-0008). The confirmation card is built by one `confirmation_view(pending)` shared with `/actions/invoke` (ADR-0015).
- `/actions/invoke`: the View Component's registry entry is the allowlist; unknown params return `422`; reversible writes record an `AssistantAction` and leave a marker message for undo; destructive writes stage a `PendingAction` and return a confirmation View Reference.
- `approve` / `reject` consume through the atomic `PendingStore.consume` (`app/core/pending.py`, ADR-0022); a lost race returns `409`. Approve revalidates params and runs `trust.run_capability`; when the result carries an `UndoSpec` it records an `AssistantAction` linked to the confirmation message, so an approved destructive write offers undo exactly like an auto-applied one.
- `approve` / `reject` resolve **two id spaces**: a staged destructive `PendingAction` first, then a bell `Suggestion` (delegating to the suggestions domain's `approve_suggestion` / `dismiss_suggestion`). This is what lets the Android bell (#132, #142) resolve suggestion cards through the device-token-reachable Conversation route; a suggestion resolve does not append a Conversation marker message. An id matching neither returns `404`, and an already-resolved suggestion returns `409 {"error":"already_resolved"}`.
- Coaching check-backs are **opened, not approved** (#179): `POST /pending-actions/{id}/approve` answers `409 {"error":"opened_not_approved"}` for `coaching_check_back`; the seed route above opens it. Android's generic Approve affordance is replaced by #190's coaching cards.
- The seeded check-back question is a plain persisted assistant message today. The richer `check_back` metadata block (task id, allowed outcomes, one-tap eligibility, expiry) and the persisted message-metadata field it needs land with #183 (migration M6).
- `undo` only works for `status == "applied"` with an `undo_capability_name`; otherwise `409`.
- Cross-domain reads: `assistant_actions` (actions per message), `planner` (slot + session feedback for session resolution), and `suggestions` (the pending bell list embedded in `GET ""`, the seeded review Pane, and the active-Panel-Set focus lookup the review write Capabilities use).
- The seeded suggestion-review message is the server-side record of "the Pane is open": the write Capabilities read its `view_references` to resolve "this"/"it", because the model only ever sees message content. `suggestions.review` is rendered in one place (`app/ai/capabilities/suggestions.py::suggestion_review_view`), shared by this seed route and every write Capability.

## Frontend

- `frontend/src/components/AssistantConversation.tsx`, `ConversationSpine.tsx`, `useConversationSpine.ts`.
- `frontend/src/hooks/useConversation.ts`, `frontend/src/api/conversation.ts`, `frontend/src/types/conversation.ts`.
- Clearing ends the current line of thought, so the Side Panel returns to idle with it: the hook drops the Panel Set, and the Clear button goes back to `/`, closing a Workspace (the expanded Side Panel, which lives on a module route) instead of letting it outlive the cleared Conversation.
- View Components registry: `frontend/src/viewComponents/registry.ts` (e.g. `ConfirmationCard`, `SessionResolutionView`).

## Tests

- Backend: `backend/tests/test_conversation.py`, `test_conversation_turn_heartbeat.py`, `test_session_resolution.py`, `test_conversation_suggestion_open.py`, `test_pane_actions.py`, `test_assistant_trust.py`, `test_conversation_coaching_seed.py`; the pending-suggestion read/resolve over the device token is covered in `test_conversation.py`.
