# Settings domain

Owns per-user preferences — push level, enabled Widgets, planner setup, destructive-action permission — and the Telegram link state. This README is the living record of what the domain does; update it when behavior changes.

## Files

- `models.py` — `UserSettings`.
- `schemas.py` — `UserSettingsResponse`, `UserSettingsUpdate` (partial update).
- `service.py` — `get_or_create`, `update_settings`.
- `router.py` — HTTP surface mounted at `/api/settings`.

## Model and invariants

- Exactly one `UserSettings` row per user (`user_id` unique); `get_or_create` lazily creates it with defaults.
- `push_level` defaults to `3` and the update schema constrains it to `1..5`.
- `enabled_widgets` defaults to `["yesterday", "open_loops", "body_today", "week_question"]`.
- `rail_collapsed_by_page` defaults to `{}`; it is legacy state from the deleted Companion Rail (ADR-0017) and is retained but no longer read by any surface. `show_planner_setup` defaults to `True`; `allow_destructive_actions` defaults to `False`.
- `telegram_chat_id` is nullable but unique (`uq_user_settings_telegram_chat_id`).

## Endpoints (`/api/settings`)

- `GET ""` — current settings (creates a defaults row if none).
- `PATCH ""` — partial update from `exclude_unset` fields; emits the `settings` Effect.
- `POST /telegram/link` — mint a one-time deep-link token via `begin_telegram_link`; `501` when the bot is not configured; declares the `settings` Effect.
- `POST /telegram/unlink` — clear `telegram_chat_id`.

## Behavior and gotchas

- Every `update_settings` write declares the `settings` Effect through `write_effect` (ADR-0007); the unlink route goes through it, and the link route declares it inside `begin_telegram_link`.
- `telegram_linked` is derived in the response (`bool(telegram_chat_id)`), not a stored column.
- `allow_destructive_actions` is read by the Conversation invoke path (`trust.execute(..., allow_destructive=...)`) to decide auto-apply vs staging.

## Frontend

- `frontend/src/pages/Settings.tsx`, `frontend/src/hooks/useSettings.ts`, `frontend/src/api/settings.ts`, `frontend/src/types/settings.ts`.
- `frontend/src/components/AssistantPermissionsPanel.tsx` toggles `allow_destructive_actions` via `useSettings`.

## Tests

- Backend: `backend/tests/domains/test_settings.py`, `backend/tests/test_settings_capabilities.py`.
