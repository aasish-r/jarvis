# Telegram domain

**Legacy — slated to retire.** Owns the Telegram bot integration: webhook ingest, account linking, reply-to-task actions, suggestion callbacks, and outbound pushes. Its free-form path still uses the legacy `input_sources` + `ExtractionEngine` capture pipeline. ADR-0001 makes the Conversation the primary interface and names Telegram for eventual removal. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `TelegramLinkToken` (6-char code, 10-minute TTL).
- `schemas.py` — `TelegramUpdate` / `TelegramMessage` / `TelegramCallbackQuery` parsers.
- `client.py` — thin Bot API client (`sendMessage`, callbacks, edit, `getFile`/download with a 10 MB cap).
- `linking.py` — generate/complete link tokens; binds `UserSettings.telegram_chat_id`.
- `inbound.py` — free-form pipeline: idempotent `InputSource`, `ExtractionEngine`, materialize/stage, journal fail-safe.
- `inbound_reply.py` + `reply_classifier.py` — reply-to-task fast path (photos → comment; keyword match; LLM fallback).
- `inbound_disambiguation.py` — stages a `PendingTelegramAction` with a candidate-task inline keyboard.
- `pending_actions.py` / `pending_actions_models.py` — TTL'd pending action rows; `pending_actions` is a thin facade over the shared `PendingStore` (`app/core/pending.py`).
- `outbound.py` — suggestion and notification pushes.
- `outbound_messages.py` / `outbound_models.py` — `(chat_id, message_id)` → task mapping.
- `photo_ingest.py` — Telegram photos → GCS comment attachments.
- `action_messages.py` — formats action confirmations.
- `router.py` — webhook + callback surface, mounted with no prefix.

## Model and invariants

- `UserSettings.telegram_chat_id` is unique per user; completing a link first clears that chat from any other user.
- `TaskOutboundMessage` unique `(chat_id, message_id)`; recording is idempotent and a later different task mapping is ignored.
- `PendingTelegramAction` TTL is 3600s; `consume()` atomically deletes so only one concurrent callback wins.
- Inbound is idempotent on `(chat_id, telegram_message_id)` via `find_telegram_input_source`; a duplicate delivery short-circuits.
- Link tokens are one-time: deleted on use or expiry.

## Endpoints

- `POST /webhook/telegram` — requires the `X-Telegram-Bot-Api-Secret-Token` header; dispatches `callback_query` or `message`. No router prefix.
- Message commands: `/start <token>` links the chat, `/undo` deletes the latest telegram `InputSource` and its Suggestions.

## Behavior and gotchas

- Inbound resolves the entry date in the user's local timezone (`app.core.time.today` / `_user_tz`) rather than the server's; an explicit Telegram timestamp is converted into the user's zone (ADR-0008).
- Text longer than 2000 chars bypasses extraction and is journaled directly ("Noted ✓").
- Extraction failure appends the text to the journal as a fail-safe and returns `error=True` so the router warns the user the structured log was not captured.
- Low-confidence meals become Suggestions; the router nudges with `LOW_CONFIDENCE_MEAL_NUDGE`.
- Reply-to-task: photos always become a comment (so a caption like "done" does not also complete the task). Confirmation replies are intentionally NOT recorded as outbound, so replying to them falls through to the free-form path instead of looping an action.
- `act:` callbacks pre-flight chat ownership before consuming the pending row; `actcancel:` deletes any staged GCS attachments.
- If `telegram_bot_token` is unset, `get_telegram_client()` returns `None` and webhooks/pushes no-op.

## Frontend

- `frontend/src/components/TelegramLink.tsx` and `types/settings.ts` (`telegram_linked`), plus `components/CommentBubble.tsx` source labels for `telegram_reply` / `telegram_ai`.

## Tests

- `backend/tests/domains/test_telegram.py`, `test_telegram_schemas.py`, `test_telegram_outbound_messages.py`, `test_telegram_pending_actions.py`, `test_telegram_models_new.py`, `test_telegram_photo_ingest.py`.
- `backend/tests/test_telegram_reply_path.py`, `test_telegram_freeform_action.py`, `test_telegram_disambiguation.py`, `test_telegram_callback_dispatch.py`, `test_telegram_inbound_reply_e2e.py`.
