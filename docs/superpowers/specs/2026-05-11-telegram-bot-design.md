# Telegram Bot Integration — Design Spec

> Quick capture via Telegram, bell notifications mirrored outbound.

## Overview

Add a Telegram bot to Jarvis that serves as a lightweight inbound capture channel (send a message → auto-committed to the right domain) and an outbound notification mirror (bell suggestions pushed to Telegram with Approve/Dismiss buttons).

## Decisions

| Topic | Decision |
|-------|----------|
| Routing | Pure natural language — same triage+extraction pipeline as journal |
| Commit model | Auto-commit with high confidence. No pending-suggestion queue for inbound Telegram |
| Edit flow | None for Phase 1 — user edits via web UI if needed |
| Outbound push | Mirror the bell in real-time — every new suggestion pushes to Telegram |
| Outbound actions | Inline Approve + Dismiss buttons on pushed messages |
| Account linking | Deep-link from Jarvis Settings UI (`t.me/Bot?start=<token>`) |
| Architecture | Webhook handler inside existing FastAPI app (Approach A) |
| Telegram library | None — thin httpx wrapper against Bot API |
| Scope | Inbound + outbound together in one build |

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        FastAPI App                           │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  POST /webhook/telegram  ──→  TelegramInboundService        │
│       (from Telegram)         ├─ identify user (chat_id)    │
│                               ├─ save InputSource(type=tg)  │
│                               ├─ run ExtractionEngine       │
│                               ├─ auto-commit via materia-   │
│                               │  lizers (same as approve)   │
│                               └─ reply with confirmation    │
│                                                             │
│  TelegramOutboundService  ←── triggered from create_sugg.  │
│       (to Telegram)           ├─ format card                │
│       ├─ send message + inline keyboard [Approve][Dismiss]  │
│       └─ POST /webhook/telegram (callback_query)            │
│            └─ approve/dismiss the suggestion                │
│                                                             │
│  POST /api/settings/telegram/link  ──→ generate deep-link   │
│  /start handler in webhook    ──→ complete account linking  │
│                                                             │
├─────────────────────────────────────────────────────────────┤
│  Shared: ExtractionEngine, Suggestion service, domain       │
│  materializers, DB session — all existing code              │
└─────────────────────────────────────────────────────────────┘
```

## Domain Structure

```
backend/app/domains/telegram/
├── __init__.py
├── client.py          # Thin httpx wrapper for Telegram Bot API
├── router.py          # POST /webhook/telegram
├── inbound.py         # Parse message → extract → commit → reply
├── outbound.py        # Push suggestions → format + send
├── linking.py         # Deep-link token generation + /start handler
└── schemas.py         # Pydantic models for Telegram update payloads
```

## Data Model

### No new domain tables — reuse existing:

- **`input_sources`** — `type="telegram"`, metadata stores `{"telegram_message_id": ..., "chat_id": ...}`
- **`user_settings`** — add `telegram_chat_id` column (nullable string)
- **`suggestions`** — outbound pushes reference existing rows

### New ephemeral table:

```
telegram_link_tokens
├── id          (uuid, PK)
├── user_id     (FK → users.id)
├── token       (string, unique, indexed)
├── expires_at  (datetime)
└── created_at  (datetime)
```

## Inbound Flow

1. **Identify user** — look up `telegram_chat_id` in `user_settings`. If not found → reply "Please link your account" with deep-link button.

2. **Save InputSource** — `type="telegram"`, `content=message.text`, `date=today`, metadata stores `telegram_message_id` and `chat_id`.

3. **Run extraction** — same `ExtractionEngine.run()` as journal. Returns `FullExtractionResult` with typed items.

4. **Auto-commit** — for each extracted item, call the existing materializer functions directly (same code path as suggestion "Approve"). Skip the pending-suggestion intermediate state.
   - If triage returns zero domains or extraction produces no items → **append** the message text to today's journal entry (create if none exists). Reply "Noted ✓".
   - If extraction returns multiple items from a single message → commit all, reply with stacked summary.

5. **Reply with confirmation** — format committed record(s) showing all parsed fields:

```
✓ Task created

Title       Call amma
Priority    P3
Scheduled   tonight
Effort      light · personal

/undo
```

### Journal append behavior

When a message doesn't extract to any structured domain, append it to today's journal entry with a separator:

```
[existing journal text]

---
[telegram message text]
```

This requires a new `append_entry(db, user_id, date, text)` function in `journal/service.py` that reads existing content and appends rather than overwrites.

### /undo command

Deletes the most recently committed record for that user (last-one-wins, no multi-undo stack). Confirms "Undone ✓".

## Outbound Flow

### Trigger point

`create_suggestion` in `suggestions/service.py` calls `notify_new_suggestion(db, suggestion)` after creating the row.

The notification function:
1. Looks up user's `telegram_chat_id` — if None, no-op
2. Checks if suggestion's InputSource has `type="telegram"` — if so, skip (avoid echo)
3. Formats the message + inline keyboard
4. Sends via Telegram client

### Message format

```
🔔 New suggestion — task

Call amma tonight

Priority    P3
Due         —
Goal        Stay close to family

[✓ Approve]  [✕ Dismiss]
```

### Callback handling

- Callback data encodes `action:suggestion_id` (e.g., `approve:abc-123`)
- Webhook parses `callback_query`, looks up user by chat_id, calls approve/dismiss service
- Answers callback with `answerCallbackQuery` to clear loading spinner
- Edits original message to show "✓ Approved" or "✕ Dismissed" (removes buttons)

## Account Linking (Deep-link)

### Step 1 — User initiates from Jarvis Settings UI

- Settings page shows "Link Telegram" section
- User clicks "Link" → backend generates random 6-char alphanumeric token
- Stores in `telegram_link_tokens` with `user_id` and `expires_at` (10 minutes TTL)
- Frontend opens `t.me/<TELEGRAM_BOT_USERNAME>?start=<token>` in new tab

### Step 2 — Telegram sends `/start <token>` to webhook

- Bot receives update with `message.text = "/start abc123"`
- Look up token in `telegram_link_tokens` — validate not expired
- Store `message.chat.id` as `telegram_chat_id` on user's `user_settings` row
- Delete token row (single-use)
- Reply in Telegram: "Linked to Jarvis as <name> ✓. Send me anything to log it."
- Frontend polls `/api/settings` to detect linking (shows green checkmark)

### Step 3 — Unlinking

- Settings page shows "Unlink" button when linked
- Clears `telegram_chat_id` from `user_settings`
- Bot no longer recognizes that chat_id

### Security

- Tokens are short-lived (10 min), single-use, random
- No sensitive data passes through Telegram
- User identity resolved by chat_id lookup (established through secure linking flow)

## Telegram API Client

Thin wrapper in `client.py` around `httpx.AsyncClient`:

- `send_message(chat_id, text, reply_markup=None)`
- `answer_callback_query(callback_query_id, text=None)`
- `edit_message_text(chat_id, message_id, text, reply_markup=None)`
- `set_webhook(url, secret_token)`
- `delete_message(chat_id, message_id)`

No library dependency — just httpx + JSON payloads against `https://api.telegram.org/bot<token>/`.

## Configuration

New env vars (added to `.env.example`):

```
TELEGRAM_BOT_TOKEN=           # from @BotFather
TELEGRAM_BOT_USERNAME=        # e.g., JarvisLifeCoachBot
TELEGRAM_WEBHOOK_SECRET=      # random string for webhook verification
```

Added to `config.py` Settings class:

```python
telegram_bot_token: str = ""
telegram_bot_username: str = ""
telegram_webhook_secret: str = ""
```

### Graceful degradation

If `TELEGRAM_BOT_TOKEN` is empty/unset:
- Webhook route is not registered
- Outbound `notify_new_suggestion` no-ops
- Settings UI hides the Telegram section

## Error Handling & Edge Cases

### Inbound

| Scenario | Behavior |
|----------|----------|
| Message from unlinked chat_id | Reply with "Link your account" + deep-link button |
| Non-text message (photo, voice, sticker) | Reply "I only understand text for now." |
| Extraction fails (LLM error) | Append to journal as fallback, reply "Noted ✓ (couldn't parse details)" |
| Empty extraction (triage returns nothing) | Append to journal, reply "Noted ✓" |
| Very long message (>2000 chars) | Treat as journal entry directly |

### Outbound

| Scenario | Behavior |
|----------|----------|
| User unlinked after suggestion created | `notify_new_suggestion` no-ops (no chat_id) |
| Telegram API down / rate limited | Log warning, don't retry. Suggestion exists in bell. Best-effort. |
| User taps Approve on already-approved suggestion | `answerCallbackQuery("Already approved")`, edit message |
| Suggestion deleted/dismissed before button tap | `answerCallbackQuery("No longer available")` |

### Webhook security

- Validate `X-Telegram-Bot-Api-Secret-Token` header on every request — reject 403 if wrong/missing
- No JWT involved — identity from chat_id lookup

## Setup & Deployment

### BotFather setup (one-time)

1. Message `@BotFather` → `/newbot` → name + username
2. Copy token → `.env` as `TELEGRAM_BOT_TOKEN`
3. Set bot commands: `/undo` — "Undo last log"

### Webhook registration

`make telegram-setup`:
```bash
curl -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
  -d "url=https://jarvis-ar.duckdns.org/webhook/telegram" \
  -d "secret_token=${TELEGRAM_WEBHOOK_SECRET}"
```

Also callable as a startup task gated by `TELEGRAM_BOT_TOKEN` being set.

### Migration

- Add `telegram_chat_id` (nullable string) to `user_settings`
- Create `telegram_link_tokens` table

## Frontend Changes (minimal)

- Settings page: add "Telegram" section — Link/Unlink button + status indicator
- Conditional render: hidden when `TELEGRAM_BOT_TOKEN` not configured (backend exposes a `/api/settings/telegram/status` endpoint or includes `telegram_linked: bool` in settings response)

## Integration Points

| Existing code | Change |
|---------------|--------|
| `suggestions/service.py:create_suggestion` | Add call to `notify_new_suggestion` at end |
| `journal/service.py` | Add `append_entry` function |
| `config.py` | Add 3 Telegram env vars |
| `user_settings` model | Add `telegram_chat_id` column |
| `main.py` | Register telegram router (conditional on token) |
| `.env.example` | Add Telegram vars |
| `Makefile` | Add `telegram-setup` target |
| Frontend Settings page | Add Telegram link/unlink section |

## Future Extensions (not in this build)

- Voice messages → speech-to-text → extraction
- Photo messages (receipts, food) → vision model → extraction
- `/status` command for quick dashboard summary
- Configurable push categories in settings
- Multi-undo stack
