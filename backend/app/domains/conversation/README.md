# Conversation domain

Owns the Conversation: the persistent thread of user and assistant turns that is the product's primary interface, plus the routes that execute the Assistant's Capabilities and confirm, approve, or undo them. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `Conversation`, `Message`.
- `schemas.py` — wire models (`ConversationOut`, `MessageOut`, `ActionOut`, turn/invoke requests).
- `service.py` — active-Conversation lifecycle and message persistence.
- `auth.py` — `get_conversation_user`: accepts a user JWT or a paired wellbeing device token (ADR-0029).
- `router.py` — HTTP surface mounted at `/api/conversation`.

## Model and invariants

- `Conversation.status` defaults to `active`; the partial unique index `uq_conversations_active_user` enforces at most one active Conversation per user.
- `Message` stores `role`, `content`, and `view_references` (opaque JSON persisted so View References survive a reload), and uses a Python microsecond `created_at` default because ordering is part of the contract.
- `list_messages` orders by `created_at, id`. `get_or_create_active` handles the create race by rolling back and taking the winner's row.
- A read must not create a Conversation: `GET ""` uses `get_active` only, so creation happens on the first turn or invoke.
- `clear_conversation` archives every active Conversation and starts a fresh one.

## Endpoints (`/api/conversation`)

- `GET ""` — active Conversation with messages and their recorded actions; returns an empty shell when none exists.
- `POST /clear` — archive active Conversations and start a fresh one.
- `POST /turn` — SSE stream of one turn; events are `thinking | token | reset | view | confirmation | done | error`, followed by `data_changed` carrying Effects.
- `POST /session-resolution` — seed a session-resolution Pane for a `focus_checkin` slot (idempotent per slot).
- `POST /actions/invoke` — invoke a View Component action's allowlisted Capability through the trust spine.
- `POST /pending-actions/{pending_id}/approve` and `/reject` — resolve a staged destructive action.
- `POST /actions/{action_id}/undo` — reverse an applied action.

## Auth (ADR-0029)

- Every route below accepts **either** a user JWT **or** a paired wellbeing device token (`{device_id}.{secret}`), via `auth.py::get_conversation_user`.
- The JWT path is tried first and **never falls back**: a well-formed, unexpired JWT with a deleted user or a password changed after `iat` keeps its specific `"User not found"` / `"Password changed, please log in again"` error rather than being masked as a device failure.
- Only a non-JWT credential (wrong signature, expired, or `device_id.secret`) is verified as a device token; the resolved `device.user_id` supplies the `User`. Device failures return the generic `"Invalid token"` and their reason is logged server-side.
- An absent or non-bearer `Authorization` header still yields `401 {"detail":"Not authenticated"}` with `WWW-Authenticate` (core `HTTPBearer`), unchanged.

## Behavior and gotchas

- `/turn` persists the turn before the client learns about its Effects; because SSE cannot carry the `X-Data-Effects` header, declared Effects ride a `data_changed` event after commit.
- The turn loop lives in `app/ai/assistant.py::stream_turn`; its cross-cutting decisions are named policies (`ClaimCorrection`, `LimitationCapture`, `ViewDedup`, ADR-0015) and relative times are grounded with the user-local clock (`app/core/time.py`, ADR-0008). The confirmation card is built by one `confirmation_view(pending)` shared with `/actions/invoke` (ADR-0015).
- `/actions/invoke`: the View Component's registry entry is the allowlist; unknown params return `422`; reversible writes record an `AssistantAction` and leave a marker message for undo; destructive writes stage a `PendingAction` and return a confirmation View Reference.
- `approve` / `reject` consume through the atomic `PendingStore.consume` (`app/core/pending.py`, ADR-0022); a lost race returns `409`. Approve revalidates params and runs `trust.run_capability`; when the result carries an `UndoSpec` it records an `AssistantAction` linked to the confirmation message, so an approved destructive write offers undo exactly like an auto-applied one.
- `undo` only works for `status == "applied"` with an `undo_capability_name`; otherwise `409`.
- Cross-domain reads: `assistant_actions` (actions per message) and `planner` (slot + session feedback for session resolution).

## Frontend

- `frontend/src/components/AssistantConversation.tsx`, `ConversationSpine.tsx`, `useConversationSpine.ts`.
- `frontend/src/hooks/useConversation.ts`, `frontend/src/api/conversation.ts`, `frontend/src/types/conversation.ts`.
- View Components registry: `frontend/src/viewComponents/registry.ts` (e.g. `ConfirmationCard`, `SessionResolutionView`).

## Tests

- Backend: `backend/tests/test_conversation.py`, `backend/tests/test_session_resolution.py`, `backend/tests/test_pane_actions.py`, `backend/tests/test_assistant_trust.py`.
