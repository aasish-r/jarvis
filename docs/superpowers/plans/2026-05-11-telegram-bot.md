# Telegram Bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Telegram bot that captures natural-language messages (auto-committed to the right domain) and mirrors bell notifications outbound with Approve/Dismiss buttons.

**Architecture:** Webhook handler inside FastAPI at `POST /webhook/telegram`. Thin httpx wrapper for Telegram Bot API. Deep-link account linking. Outbound push triggered from `create_suggestion`. No new library dependencies beyond httpx (already present).

**Tech Stack:** Python/FastAPI, httpx, SQLAlchemy, Alembic, React/TypeScript (minimal Settings UI)

---

## File Map

### New files
| Path | Responsibility |
|------|---------------|
| `backend/app/domains/telegram/__init__.py` | Package marker |
| `backend/app/domains/telegram/client.py` | Thin httpx wrapper for Telegram Bot API |
| `backend/app/domains/telegram/schemas.py` | Pydantic models for Telegram webhook payloads |
| `backend/app/domains/telegram/router.py` | `POST /webhook/telegram` route |
| `backend/app/domains/telegram/inbound.py` | Parse message → extract → auto-commit → reply |
| `backend/app/domains/telegram/outbound.py` | Push suggestions to Telegram with inline keyboards |
| `backend/app/domains/telegram/linking.py` | Deep-link token generation + /start verification |
| `backend/app/domains/telegram/models.py` | `TelegramLinkToken` SQLAlchemy model |
| `backend/tests/domains/test_telegram.py` | Tests for all telegram domain logic |
| `frontend/src/components/TelegramLink.tsx` | Link/Unlink UI component for settings |

### Modified files
| Path | Change |
|------|--------|
| `backend/app/config.py` | Add 3 telegram env vars |
| `backend/app/domains/settings/models.py` | Add `telegram_chat_id` column |
| `backend/app/domains/settings/schemas.py` | Add `telegram_chat_id` + `telegram_linked` to response |
| `backend/app/domains/suggestions/service.py` | Call `notify_new_suggestion` in `create_suggestion` |
| `backend/app/domains/journal/service.py` | Add `append_entry` function |
| `backend/app/main.py` | Conditionally register telegram router |
| `backend/tests/conftest.py` | Import telegram models |
| `backend/.env.example` | Add telegram env vars |
| `Makefile` | Add `telegram-setup` target |
| `frontend/src/layouts/AppLayout.tsx` | Add Settings nav link (if not present) |

### Migration
| Path | Change |
|------|--------|
| `backend/alembic/versions/<auto>_add_telegram.py` | Add `telegram_chat_id` to `user_settings`, create `telegram_link_tokens` table |

---

## Task 1: Configuration + Models

**Files:**
- Modify: `backend/app/config.py`
- Modify: `backend/app/domains/settings/models.py`
- Create: `backend/app/domains/telegram/__init__.py`
- Create: `backend/app/domains/telegram/models.py`
- Modify: `backend/.env.example`
- Test: `backend/tests/domains/test_telegram.py`

- [ ] **Step 1: Add telegram env vars to config**

In `backend/app/config.py`, add these fields to the `Settings` class:

```python
telegram_bot_token: str = ""
telegram_bot_username: str = ""
telegram_webhook_secret: str = ""
```

- [ ] **Step 2: Add telegram_chat_id to UserSettings model**

In `backend/app/domains/settings/models.py`, add after `rail_collapsed_by_page`:

```python
telegram_chat_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
```

- [ ] **Step 3: Update settings schemas**

In `backend/app/domains/settings/schemas.py`, add to `UserSettingsResponse`:

```python
telegram_chat_id: str | None = None
telegram_linked: bool = False
```

Add a validator or computed field:

```python
@model_validator(mode="before")
@classmethod
def compute_telegram_linked(cls, data):
    if hasattr(data, "telegram_chat_id"):
        obj = data
        chat_id = obj.telegram_chat_id
    else:
        chat_id = data.get("telegram_chat_id")
    if isinstance(data, dict):
        data["telegram_linked"] = bool(chat_id)
    return data
```

In `UserSettingsUpdate`, add:

```python
telegram_chat_id: str | None = None
```

- [ ] **Step 4: Create telegram domain package + link token model**

Create `backend/app/domains/telegram/__init__.py` (empty).

Create `backend/app/domains/telegram/models.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class TelegramLinkToken(Base):
    __tablename__ = "telegram_link_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    token: Mapped[str] = mapped_column(String(10), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
```

- [ ] **Step 5: Update .env.example**

Append to `backend/.env.example`:

```
# Telegram Bot (optional — leave empty to disable)
TELEGRAM_BOT_TOKEN=
TELEGRAM_BOT_USERNAME=
TELEGRAM_WEBHOOK_SECRET=
```

- [ ] **Step 6: Generate and run migration**

```bash
cd backend && . venv/bin/activate && alembic revision --autogenerate -m "add telegram support"
cd backend && . venv/bin/activate && alembic upgrade head
```

- [ ] **Step 7: Update test conftest**

In `backend/tests/conftest.py`, add import:

```python
import app.domains.telegram.models  # noqa: F401
```

- [ ] **Step 8: Write test for config + model**

Create `backend/tests/domains/test_telegram.py`:

```python
import pytest
from datetime import datetime, timedelta
from app.domains.telegram.models import TelegramLinkToken
from app.domains.settings.models import UserSettings


async def test_link_token_model(db):
    """TelegramLinkToken can be created and queried."""
    from app.core.models import User
    user = User(email="tg@test.com", password_hash="x", name="TG User")
    db.add(user)
    await db.flush()

    token = TelegramLinkToken(
        user_id=user.id,
        token="abc123",
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )
    db.add(token)
    await db.flush()

    assert token.id is not None
    assert token.token == "abc123"


async def test_user_settings_telegram_chat_id(db):
    """UserSettings stores telegram_chat_id."""
    from app.core.models import User
    user = User(email="tg2@test.com", password_hash="x", name="TG User 2")
    db.add(user)
    await db.flush()

    settings = UserSettings(user_id=user.id, telegram_chat_id="12345678")
    db.add(settings)
    await db.flush()

    assert settings.telegram_chat_id == "12345678"
```

- [ ] **Step 9: Run tests**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v
```

Expected: PASS

- [ ] **Step 10: Commit**

```bash
git add backend/app/config.py backend/app/domains/settings/models.py \
  backend/app/domains/settings/schemas.py \
  backend/app/domains/telegram/ backend/tests/domains/test_telegram.py \
  backend/tests/conftest.py backend/alembic/versions/ .env.example
git commit -m "feat(telegram): config, models, and migration for telegram integration"
```

---

## Task 2: Telegram API Client

**Files:**
- Create: `backend/app/domains/telegram/client.py`
- Test: `backend/tests/domains/test_telegram.py` (append)

- [ ] **Step 1: Write failing test for TelegramClient**

Append to `backend/tests/domains/test_telegram.py`:

```python
import httpx
import pytest
from unittest.mock import AsyncMock, patch

from app.domains.telegram.client import TelegramClient


@pytest.fixture
def tg_client():
    return TelegramClient(token="fake-token")


async def test_send_message(tg_client):
    mock_response = httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
    with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
        result = await tg_client.send_message(chat_id="123", text="Hello")
        assert result == {"message_id": 1}


async def test_send_message_with_inline_keyboard(tg_client):
    mock_response = httpx.Response(200, json={"ok": True, "result": {"message_id": 2}})
    keyboard = [[{"text": "Approve", "callback_data": "approve:xyz"}]]
    with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
        result = await tg_client.send_message(chat_id="123", text="Hi", reply_markup={"inline_keyboard": keyboard})
        assert result == {"message_id": 2}


async def test_answer_callback_query(tg_client):
    mock_response = httpx.Response(200, json={"ok": True, "result": True})
    with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
        result = await tg_client.answer_callback_query("qid123", text="Done")
        assert result is True


async def test_edit_message_text(tg_client):
    mock_response = httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
    with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
        result = await tg_client.edit_message_text(chat_id="123", message_id=1, text="Updated")
        assert result == {"message_id": 1}
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py::test_send_message -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'app.domains.telegram.client'`

- [ ] **Step 3: Implement TelegramClient**

Create `backend/app/domains/telegram/client.py`:

```python
import logging

import httpx

logger = logging.getLogger(__name__)

BASE_URL = "https://api.telegram.org/bot{token}"


class TelegramClient:
    def __init__(self, token: str):
        self._token = token
        self._base = BASE_URL.format(token=token)
        self._http = httpx.AsyncClient(timeout=10.0)

    async def _post(self, method: str, data: dict) -> dict | bool:
        url = f"{self._base}/{method}"
        response = await self._http.post(url, json=data)
        body = response.json()
        if not body.get("ok"):
            logger.error("Telegram API error method=%s response=%s", method, body)
            return None
        return body.get("result")

    async def send_message(
        self, chat_id: str, text: str, reply_markup: dict | None = None
    ) -> dict | None:
        data = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        if reply_markup:
            data["reply_markup"] = reply_markup
        return await self._post("sendMessage", data)

    async def answer_callback_query(
        self, callback_query_id: str, text: str | None = None
    ) -> bool | None:
        data = {"callback_query_id": callback_query_id}
        if text:
            data["text"] = text
        return await self._post("answerCallbackQuery", data)

    async def edit_message_text(
        self,
        chat_id: str,
        message_id: int,
        text: str,
        reply_markup: dict | None = None,
    ) -> dict | None:
        data = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "HTML",
        }
        if reply_markup:
            data["reply_markup"] = reply_markup
        return await self._post("editMessageText", data)

    async def set_webhook(self, url: str, secret_token: str) -> bool | None:
        return await self._post("setWebhook", {"url": url, "secret_token": secret_token})

    async def delete_message(self, chat_id: str, message_id: int) -> bool | None:
        return await self._post("deleteMessage", {"chat_id": chat_id, "message_id": message_id})
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v -k "client or send_message or callback or edit_message"
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/telegram/client.py backend/tests/domains/test_telegram.py
git commit -m "feat(telegram): thin httpx wrapper for Telegram Bot API"
```

---

## Task 3: Schemas for Telegram Webhook Payloads

**Files:**
- Create: `backend/app/domains/telegram/schemas.py`
- Test: `backend/tests/domains/test_telegram.py` (append)

- [ ] **Step 1: Write test for schema parsing**

Append to `backend/tests/domains/test_telegram.py`:

```python
from app.domains.telegram.schemas import TelegramUpdate, TelegramMessage, TelegramCallbackQuery


def test_parse_text_message():
    raw = {
        "update_id": 1,
        "message": {
            "message_id": 42,
            "chat": {"id": 12345, "type": "private"},
            "from": {"id": 12345, "first_name": "Test"},
            "text": "weight 95kg",
            "date": 1715400000,
        },
    }
    update = TelegramUpdate.model_validate(raw)
    assert update.message is not None
    assert update.message.text == "weight 95kg"
    assert update.message.chat.id == 12345


def test_parse_callback_query():
    raw = {
        "update_id": 2,
        "callback_query": {
            "id": "cb123",
            "from": {"id": 12345, "first_name": "Test"},
            "message": {
                "message_id": 42,
                "chat": {"id": 12345, "type": "private"},
                "from": {"id": 99, "first_name": "Bot"},
                "text": "Suggestion",
                "date": 1715400000,
            },
            "data": "approve:suggestion-uuid-123",
        },
    }
    update = TelegramUpdate.model_validate(raw)
    assert update.callback_query is not None
    assert update.callback_query.data == "approve:suggestion-uuid-123"
    assert update.callback_query.message.chat.id == 12345


def test_parse_start_command():
    raw = {
        "update_id": 3,
        "message": {
            "message_id": 1,
            "chat": {"id": 99999, "type": "private"},
            "from": {"id": 99999, "first_name": "New"},
            "text": "/start abc123",
            "date": 1715400000,
        },
    }
    update = TelegramUpdate.model_validate(raw)
    assert update.message.text == "/start abc123"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py::test_parse_text_message -v
```

Expected: FAIL — `ImportError`

- [ ] **Step 3: Implement schemas**

Create `backend/app/domains/telegram/schemas.py`:

```python
from pydantic import BaseModel


class TelegramChat(BaseModel):
    id: int
    type: str


class TelegramUser(BaseModel):
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None


class TelegramMessage(BaseModel):
    message_id: int
    chat: TelegramChat
    from_: TelegramUser | None = None
    text: str | None = None
    date: int

    class Config:
        populate_by_name = True

    def model_post_init(self, __context) -> None:
        pass


class TelegramCallbackQuery(BaseModel):
    id: str
    from_: TelegramUser | None = None
    message: TelegramMessage | None = None
    data: str | None = None


class TelegramUpdate(BaseModel):
    update_id: int
    message: TelegramMessage | None = None
    callback_query: TelegramCallbackQuery | None = None
```

Note: Pydantic v2 handles the `from` field — we use `from_` in Python. Add field alias:

```python
from pydantic import BaseModel, Field


class TelegramMessage(BaseModel):
    message_id: int
    chat: TelegramChat
    from_user: TelegramUser | None = Field(default=None, alias="from")
    text: str | None = None
    date: int

    model_config = {"populate_by_name": True}


class TelegramCallbackQuery(BaseModel):
    id: str
    from_user: TelegramUser | None = Field(default=None, alias="from")
    message: TelegramMessage | None = None
    data: str | None = None

    model_config = {"populate_by_name": True}
```

Update the test imports and field access accordingly (tests access `.text`, `.chat.id`, `.data` which are unchanged).

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v -k "parse"
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/telegram/schemas.py backend/tests/domains/test_telegram.py
git commit -m "feat(telegram): pydantic schemas for Telegram webhook payloads"
```

---

## Task 4: Account Linking

**Files:**
- Create: `backend/app/domains/telegram/linking.py`
- Modify: `backend/app/domains/settings/router.py`
- Test: `backend/tests/domains/test_telegram.py` (append)

- [ ] **Step 1: Write failing tests for linking**

Append to `backend/tests/domains/test_telegram.py`:

```python
from datetime import datetime, timedelta, UTC
from app.domains.telegram.linking import generate_link_token, complete_linking
from app.domains.telegram.models import TelegramLinkToken
from app.domains.settings.models import UserSettings
from app.core.models import User


async def _create_user(db, email="link@test.com"):
    user = User(email=email, password_hash="x", name="Link User")
    db.add(user)
    await db.flush()
    settings = UserSettings(user_id=user.id)
    db.add(settings)
    await db.flush()
    return user


async def test_generate_link_token(db):
    user = await _create_user(db)
    token = await generate_link_token(db, user.id)
    assert len(token) == 6
    assert token.isalnum()


async def test_complete_linking_valid_token(db):
    user = await _create_user(db)
    token = await generate_link_token(db, user.id)
    result = await complete_linking(db, token, chat_id="777888")
    assert result is not None
    assert result.telegram_chat_id == "777888"


async def test_complete_linking_expired_token(db):
    user = await _create_user(db)
    token_obj = TelegramLinkToken(
        user_id=user.id,
        token="expired1",
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    db.add(token_obj)
    await db.flush()
    result = await complete_linking(db, "expired1", chat_id="111")
    assert result is None


async def test_complete_linking_invalid_token(db):
    result = await complete_linking(db, "nonexistent", chat_id="111")
    assert result is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py::test_generate_link_token -v
```

Expected: FAIL — `ImportError`

- [ ] **Step 3: Implement linking service**

Create `backend/app/domains/telegram/linking.py`:

```python
import logging
import secrets
import string
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.settings.models import UserSettings
from app.domains.telegram.models import TelegramLinkToken

logger = logging.getLogger(__name__)

TOKEN_LENGTH = 6
TOKEN_TTL_MINUTES = 10


def _generate_random_token() -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(TOKEN_LENGTH))


async def generate_link_token(db: AsyncSession, user_id: str) -> str:
    # Delete any existing tokens for this user
    await db.execute(
        delete(TelegramLinkToken).where(TelegramLinkToken.user_id == user_id)
    )

    token = _generate_random_token()
    link_token = TelegramLinkToken(
        user_id=user_id,
        token=token,
        expires_at=datetime.now(UTC) + timedelta(minutes=TOKEN_TTL_MINUTES),
    )
    db.add(link_token)
    await db.flush()
    logger.info("Link token generated user=%s", user_id)
    return token


async def complete_linking(
    db: AsyncSession, token: str, chat_id: str
) -> UserSettings | None:
    result = await db.execute(
        select(TelegramLinkToken).where(TelegramLinkToken.token == token)
    )
    link_token = result.scalar_one_or_none()

    if link_token is None:
        logger.info("Link token not found token=%s", token)
        return None

    if link_token.expires_at < datetime.now(UTC):
        logger.info("Link token expired token=%s user=%s", token, link_token.user_id)
        await db.delete(link_token)
        await db.flush()
        return None

    # Update user settings with chat_id
    settings_result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == link_token.user_id)
    )
    settings = settings_result.scalar_one_or_none()
    if settings is None:
        settings = UserSettings(user_id=link_token.user_id, telegram_chat_id=chat_id)
        db.add(settings)
    else:
        settings.telegram_chat_id = chat_id

    # Clean up token
    await db.delete(link_token)
    await db.flush()
    logger.info("Account linked user=%s chat_id=%s", link_token.user_id, chat_id)
    return settings
```

- [ ] **Step 4: Add link endpoint to settings router**

In `backend/app/domains/settings/router.py`, add:

```python
from app.config import settings as app_settings
from app.domains.telegram.linking import generate_link_token


@router.post("/telegram/link")
async def telegram_link_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not app_settings.telegram_bot_token:
        raise HTTPException(status_code=501, detail="Telegram not configured")
    token = await generate_link_token(db, current_user.id)
    bot_username = app_settings.telegram_bot_username
    deep_link = f"https://t.me/{bot_username}?start={token}"
    return {"deep_link": deep_link, "token": token}


@router.post("/telegram/unlink")
async def telegram_unlink_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.domains.settings.service import get_or_create, update_settings as update_s
    settings = await get_or_create(db, current_user.id)
    await update_s(db, settings, {"telegram_chat_id": None})
    return {"unlinked": True}
```

Add the `HTTPException` import if not already present.

- [ ] **Step 5: Run tests to verify they pass**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v -k "link"
```

Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/telegram/linking.py backend/app/domains/settings/router.py \
  backend/tests/domains/test_telegram.py
git commit -m "feat(telegram): deep-link account linking with token generation"
```

---

## Task 5: Journal Append Function

**Files:**
- Modify: `backend/app/domains/journal/service.py`
- Test: `backend/tests/domains/test_telegram.py` (append)

- [ ] **Step 1: Write failing test**

Append to `backend/tests/domains/test_telegram.py`:

```python
from datetime import date
from app.domains.journal.service import append_entry, get_entry, upsert_entry


async def test_append_entry_no_existing(db):
    user = await _create_user(db, "append1@test.com")
    today = date.today()
    entry = await append_entry(db, user.id, today, "first message")
    assert entry.content == "first message"


async def test_append_entry_existing(db):
    user = await _create_user(db, "append2@test.com")
    today = date.today()
    await upsert_entry(db, user.id, today, "Morning journal entry.")
    entry = await append_entry(db, user.id, today, "telegram thought")
    assert "Morning journal entry." in entry.content
    assert "telegram thought" in entry.content
    assert "\n\n---\n" in entry.content
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py::test_append_entry_no_existing -v
```

Expected: FAIL — `ImportError: cannot import name 'append_entry'`

- [ ] **Step 3: Implement append_entry**

In `backend/app/domains/journal/service.py`, add after `upsert_entry`:

```python
async def append_entry(db: AsyncSession, user_id: str, entry_date: date, text: str) -> InputSource:
    result = await db.execute(
        select(InputSource).where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date == entry_date,
        )
    )
    entry = result.scalar_one_or_none()
    if entry is None:
        entry = InputSource(user_id=user_id, type="journal", content=text, date=entry_date)
        db.add(entry)
    else:
        entry.content = f"{entry.content}\n\n---\n{text}"
    await db.flush()
    logger.info("Journal entry appended date=%s user=%s id=%s", entry_date, user_id, entry.id)
    await db.refresh(entry)
    return entry
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v -k "append"
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/journal/service.py backend/tests/domains/test_telegram.py
git commit -m "feat(journal): append_entry function for telegram fallback"
```

---

## Task 6: Inbound Message Processing

**Files:**
- Create: `backend/app/domains/telegram/inbound.py`
- Test: `backend/tests/domains/test_telegram.py` (append)

- [ ] **Step 1: Write failing test for inbound processing**

Append to `backend/tests/domains/test_telegram.py`:

```python
from unittest.mock import AsyncMock, patch, MagicMock
from app.domains.telegram.inbound import process_message
from app.ai.schemas import FullExtractionResult, ExtractedItem


async def test_process_message_extracts_task(db):
    user = await _create_user(db, "inbound@test.com")
    settings_result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == user.id)
    )
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "55555"
    await db.flush()

    extracted = FullExtractionResult(items=[
        ExtractedItem(
            type="task",
            body_text="Call amma tonight",
            parsed_data={"title": "Call amma tonight", "priority": 3},
        )
    ])

    with patch("app.domains.telegram.inbound.ExtractionEngine") as MockEngine:
        mock_engine = MockEngine.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        result = await process_message(db, user.id, "Call amma tonight", message_id=42, chat_id="55555")

    assert result["committed"] == 1
    assert result["items"][0]["type"] == "task"


async def test_process_message_empty_extraction_appends_journal(db):
    user = await _create_user(db, "inbound2@test.com")
    settings_result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == user.id)
    )
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "55556"
    await db.flush()

    extracted = FullExtractionResult(items=[])

    with patch("app.domains.telegram.inbound.ExtractionEngine") as MockEngine:
        mock_engine = MockEngine.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        result = await process_message(db, user.id, "this work is hard", message_id=43, chat_id="55556")

    assert result["committed"] == 0
    assert result["journal_appended"] is True

    # Verify journal entry exists
    from app.domains.journal.service import get_entry
    entry = await get_entry(db, user.id, date.today())
    assert "this work is hard" in entry.content
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py::test_process_message_extracts_task -v
```

Expected: FAIL — `ImportError`

- [ ] **Step 3: Implement inbound processing**

Create `backend/app/domains/telegram/inbound.py`:

```python
import logging
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.extraction import ExtractionEngine
from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.config import settings as app_settings
from app.core.inputs.service import create_input_source
from app.domains.goals.service import list_goals
from app.domains.journal.service import append_entry
from app.domains.suggestions.service import MATERIALIZE_MAP

logger = logging.getLogger(__name__)


def _format_confirmation(item: ExtractedItem) -> str:
    lines = [f"✓ <b>{item.type.title()} logged</b>\n"]
    for key, value in (item.parsed_data or {}).items():
        if value is not None and value != "" and value != []:
            label = key.replace("_", " ").title()
            lines.append(f"<b>{label}</b>  {value}")
    return "\n".join(lines)


async def process_message(
    db: AsyncSession,
    user_id: str,
    text: str,
    message_id: int,
    chat_id: str,
) -> dict:
    today = date.today()

    # Save InputSource
    input_source = await create_input_source(db, user_id, {
        "type": "telegram",
        "content": text,
        "date": today,
        "metadata": {"telegram_message_id": message_id, "chat_id": chat_id},
    })

    # Run extraction
    llm = LiteLLMClient(model=app_settings.extraction_model, api_key=app_settings.llm_api_key)
    engine = ExtractionEngine(llm)

    goals = await list_goals(db, user_id)
    goals_context = [
        {"id": g.id, "name": g.name, "description": g.description, "why": g.why} for g in goals
    ]

    try:
        extraction = await engine.run(text, goals=goals_context, today=today)
    except Exception:
        logger.error("Extraction failed for telegram message user=%s", user_id, exc_info=True)
        await append_entry(db, user_id, today, text)
        return {"committed": 0, "journal_appended": True, "items": [], "error": True}

    if not extraction.items:
        await append_entry(db, user_id, today, text)
        return {"committed": 0, "journal_appended": True, "items": []}

    # Auto-commit each extracted item via materializers
    committed_items = []
    for item in extraction.items:
        table_name, materialize_fn = MATERIALIZE_MAP.get(item.type, (None, None))
        if materialize_fn is None:
            logger.warning("Unknown extraction type=%s, skipping", item.type)
            continue

        # Build a mock-suggestion-like object for the materializer
        from app.domains.suggestions.models import Suggestion
        pseudo_suggestion = Suggestion(
            user_id=user_id,
            input_source_id=input_source.id,
            type=item.type,
            body_text=item.body_text,
            parsed_data=item.parsed_data or {},
            goal_id=item.goal_id,
            status="approved",
        )
        db.add(pseudo_suggestion)
        await db.flush()

        materialize_fn(db, user_id, pseudo_suggestion)
        committed_items.append({
            "type": item.type,
            "body_text": item.body_text,
            "parsed_data": item.parsed_data,
            "confirmation": _format_confirmation(item),
        })

    await db.flush()
    logger.info(
        "Telegram inbound processed user=%s committed=%d",
        user_id,
        len(committed_items),
    )

    return {
        "committed": len(committed_items),
        "journal_appended": False,
        "items": committed_items,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v -k "process_message"
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/domains/telegram/inbound.py backend/tests/domains/test_telegram.py
git commit -m "feat(telegram): inbound message processing with auto-commit"
```

---

## Task 7: Outbound Notification Push

**Files:**
- Create: `backend/app/domains/telegram/outbound.py`
- Modify: `backend/app/domains/suggestions/service.py`
- Test: `backend/tests/domains/test_telegram.py` (append)

- [ ] **Step 1: Write failing test for outbound**

Append to `backend/tests/domains/test_telegram.py`:

```python
from app.domains.telegram.outbound import notify_new_suggestion, format_suggestion_message
from app.domains.suggestions.models import Suggestion


def test_format_suggestion_message_task():
    suggestion = MagicMock()
    suggestion.id = "sugg-1"
    suggestion.type = "task"
    suggestion.body_text = "Call amma tonight"
    suggestion.parsed_data = {"title": "Call amma tonight", "priority": 3, "due_date": None}
    suggestion.goal_id = None

    text, keyboard = format_suggestion_message(suggestion)
    assert "task" in text.lower()
    assert "Call amma tonight" in text
    assert len(keyboard["inline_keyboard"]) == 1
    assert keyboard["inline_keyboard"][0][0]["callback_data"] == "approve:sugg-1"
    assert keyboard["inline_keyboard"][0][1]["callback_data"] == "dismiss:sugg-1"


async def test_notify_new_suggestion_sends_message(db):
    user = await _create_user(db, "outbound@test.com")
    settings_result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == user.id)
    )
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "77777"
    await db.flush()

    suggestion = Suggestion(
        user_id=user.id,
        type="task",
        body_text="Buy groceries",
        parsed_data={"title": "Buy groceries", "priority": 2},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    with patch("app.domains.telegram.outbound.get_telegram_client") as mock_get_client:
        mock_client = AsyncMock()
        mock_get_client.return_value = mock_client
        mock_client.send_message = AsyncMock(return_value={"message_id": 99})

        await notify_new_suggestion(db, suggestion)

        mock_client.send_message.assert_called_once()
        call_args = mock_client.send_message.call_args
        assert call_args.kwargs["chat_id"] == "77777"


async def test_notify_skips_telegram_sourced_suggestions(db):
    user = await _create_user(db, "outbound2@test.com")
    settings_result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == user.id)
    )
    settings = settings_result.scalar_one()
    settings.telegram_chat_id = "88888"
    await db.flush()

    # Create a telegram input source
    input_source = await create_input_source(db, user.id, {
        "type": "telegram",
        "content": "test",
        "date": date.today(),
    })

    suggestion = Suggestion(
        user_id=user.id,
        input_source_id=input_source.id,
        type="task",
        body_text="From telegram",
        parsed_data={},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()

    with patch("app.domains.telegram.outbound.get_telegram_client") as mock_get_client:
        mock_client = AsyncMock()
        mock_get_client.return_value = mock_client

        await notify_new_suggestion(db, suggestion)

        mock_client.send_message.assert_not_called()
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py::test_format_suggestion_message_task -v
```

Expected: FAIL — `ImportError`

- [ ] **Step 3: Implement outbound service**

Create `backend/app/domains/telegram/outbound.py`:

```python
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.core.models import InputSource
from app.domains.settings.models import UserSettings
from app.domains.suggestions.models import Suggestion
from app.domains.telegram.client import TelegramClient

logger = logging.getLogger(__name__)

_client: TelegramClient | None = None


def get_telegram_client() -> TelegramClient | None:
    global _client
    if not app_settings.telegram_bot_token:
        return None
    if _client is None:
        _client = TelegramClient(token=app_settings.telegram_bot_token)
    return _client


def format_suggestion_message(suggestion: Suggestion) -> tuple[str, dict]:
    lines = [f"🔔 <b>New suggestion — {suggestion.type}</b>\n"]
    lines.append(suggestion.body_text)
    lines.append("")

    parsed = suggestion.parsed_data or {}
    for key, value in parsed.items():
        if value is not None and value != "" and value != [] and key != "ai_reasoning":
            label = key.replace("_", " ").title()
            lines.append(f"<b>{label}</b>  {value}")

    text = "\n".join(lines)
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "✓ Approve", "callback_data": f"approve:{suggestion.id}"},
                {"text": "✕ Dismiss", "callback_data": f"dismiss:{suggestion.id}"},
            ]
        ]
    }
    return text, keyboard


async def notify_new_suggestion(db: AsyncSession, suggestion: Suggestion) -> None:
    client = get_telegram_client()
    if client is None:
        return

    # Look up user's telegram chat_id
    result = await db.execute(
        select(UserSettings).where(UserSettings.user_id == suggestion.user_id)
    )
    settings = result.scalar_one_or_none()
    if settings is None or not settings.telegram_chat_id:
        return

    # Skip if suggestion originated from telegram
    if suggestion.input_source_id:
        source_result = await db.execute(
            select(InputSource).where(InputSource.id == suggestion.input_source_id)
        )
        source = source_result.scalar_one_or_none()
        if source and source.type == "telegram":
            logger.debug("Skipping telegram push for telegram-sourced suggestion id=%s", suggestion.id)
            return

    text, keyboard = format_suggestion_message(suggestion)

    try:
        await client.send_message(
            chat_id=settings.telegram_chat_id,
            text=text,
            reply_markup=keyboard,
        )
        logger.info("Telegram push sent suggestion=%s user=%s", suggestion.id, suggestion.user_id)
    except Exception:
        logger.warning(
            "Telegram push failed suggestion=%s user=%s",
            suggestion.id,
            suggestion.user_id,
            exc_info=True,
        )
```

- [ ] **Step 4: Hook into create_suggestion**

In `backend/app/domains/suggestions/service.py`, modify `create_suggestion`:

```python
async def create_suggestion(db: AsyncSession, user_id: str, data: dict) -> Suggestion:
    suggestion = Suggestion(user_id=user_id, **data)
    db.add(suggestion)
    await db.flush()
    logger.info("Suggestion created id=%s type=%s user=%s", suggestion.id, suggestion.type, user_id)

    # Push to Telegram (best-effort, non-blocking)
    try:
        from app.domains.telegram.outbound import notify_new_suggestion
        await notify_new_suggestion(db, suggestion)
    except Exception:
        logger.warning("Telegram notification failed suggestion=%s", suggestion.id, exc_info=True)

    return suggestion
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v -k "outbound or format_suggestion or notify"
```

Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/domains/telegram/outbound.py backend/app/domains/suggestions/service.py \
  backend/tests/domains/test_telegram.py
git commit -m "feat(telegram): outbound suggestion push with inline approve/dismiss buttons"
```

---

## Task 8: Webhook Router

**Files:**
- Create: `backend/app/domains/telegram/router.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/domains/test_telegram.py` (append)

- [ ] **Step 1: Write failing test for webhook endpoint**

Append to `backend/tests/domains/test_telegram.py`:

```python
async def test_webhook_rejects_missing_secret(client):
    response = await client.post("/webhook/telegram", json={"update_id": 1})
    assert response.status_code == 403


async def test_webhook_rejects_wrong_secret(client):
    response = await client.post(
        "/webhook/telegram",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
    )
    assert response.status_code == 403
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py::test_webhook_rejects_missing_secret -v
```

Expected: FAIL — 404 (route doesn't exist yet)

- [ ] **Step 3: Implement webhook router**

Create `backend/app/domains/telegram/router.py`:

```python
import logging
from datetime import date

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as app_settings
from app.core.db import get_async_session
from app.domains.settings.models import UserSettings
from app.domains.suggestions.service import approve_suggestion, dismiss_suggestion, get_suggestion
from app.domains.telegram.client import TelegramClient
from app.domains.telegram.inbound import process_message
from app.domains.telegram.linking import complete_linking
from app.domains.telegram.outbound import get_telegram_client
from app.domains.telegram.schemas import TelegramUpdate

logger = logging.getLogger(__name__)

router = APIRouter(tags=["telegram"])


@router.post("/webhook/telegram")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    # Validate secret
    if (
        not app_settings.telegram_webhook_secret
        or x_telegram_bot_api_secret_token != app_settings.telegram_webhook_secret
    ):
        raise HTTPException(status_code=403, detail="Forbidden")

    body = await request.json()
    update = TelegramUpdate.model_validate(body)

    # Handle callback queries (button presses)
    if update.callback_query:
        await _handle_callback(update)
        return {"ok": True}

    # Handle messages
    if update.message:
        if not update.message.text:
            # Non-text messages (photos, voice, stickers)
            client = get_telegram_client()
            if client and update.message.chat:
                await client.send_message(
                    chat_id=str(update.message.chat.id),
                    text="I only understand text for now.",
                )
            return {"ok": True}
        await _handle_message(update)
        return {"ok": True}

    return {"ok": True}


async def _handle_message(update: TelegramUpdate) -> None:
    message = update.message
    chat_id = str(message.chat.id)
    text = message.text

    client = get_telegram_client()
    if client is None:
        return

    # Handle /start command (account linking)
    if text.startswith("/start "):
        token = text[7:].strip()
        await _handle_start(client, chat_id, token)
        return

    # Handle /undo command
    if text.strip() == "/undo":
        await _handle_undo(client, chat_id)
        return

    # Look up user by chat_id
    async with get_async_session() as db:
        result = await db.execute(
            select(UserSettings).where(UserSettings.telegram_chat_id == chat_id)
        )
        settings = result.scalar_one_or_none()

        if settings is None:
            bot_username = app_settings.telegram_bot_username
            await client.send_message(
                chat_id=chat_id,
                text="Please link your Jarvis account first.",
                reply_markup={
                    "inline_keyboard": [
                        [{"text": "Open Jarvis Settings", "url": f"https://t.me/{bot_username}"}]
                    ]
                },
            )
            return

        # Long messages (>2000 chars) go straight to journal — likely journaling, not quick capture
        if len(text) > 2000:
            from app.domains.journal.service import append_entry
            await append_entry(db, settings.user_id, date.today(), text)
            await db.commit()
            await client.send_message(chat_id=chat_id, text="Noted ✓")
            return

        # Process the message
        result = await process_message(
            db, settings.user_id, text, message_id=message.message_id, chat_id=chat_id
        )
        await db.commit()

    # Send confirmation reply
    if result.get("journal_appended"):
        await client.send_message(chat_id=chat_id, text="Noted ✓")
    elif result.get("items"):
        for item in result["items"]:
            await client.send_message(chat_id=chat_id, text=item["confirmation"])
    else:
        await client.send_message(chat_id=chat_id, text="Noted ✓")


async def _handle_start(client: TelegramClient, chat_id: str, token: str) -> None:
    async with get_async_session() as db:
        settings = await complete_linking(db, token, chat_id=chat_id)
        if settings is None:
            await client.send_message(
                chat_id=chat_id,
                text="Link expired or invalid. Please try again from Jarvis Settings.",
            )
            return
        await db.commit()

    # Fetch user name for greeting
    await client.send_message(
        chat_id=chat_id,
        text="✓ Linked to Jarvis! Send me anything to log it.",
    )


async def _handle_undo(client: TelegramClient, chat_id: str) -> None:
    # Find last telegram input source for this user and delete associated records
    async with get_async_session() as db:
        from app.core.models import InputSource

        result = await db.execute(
            select(UserSettings).where(UserSettings.telegram_chat_id == chat_id)
        )
        settings = result.scalar_one_or_none()
        if settings is None:
            await client.send_message(chat_id=chat_id, text="Account not linked.")
            return

        # Find most recent telegram input source
        source_result = await db.execute(
            select(InputSource)
            .where(InputSource.user_id == settings.user_id, InputSource.type == "telegram")
            .order_by(InputSource.created_at.desc())
            .limit(1)
        )
        source = source_result.scalar_one_or_none()

        if source is None:
            await client.send_message(chat_id=chat_id, text="Nothing to undo.")
            return

        # Delete suggestions linked to this input source
        from app.domains.suggestions.models import Suggestion

        sugg_result = await db.execute(
            select(Suggestion).where(Suggestion.input_source_id == source.id)
        )
        for sugg in sugg_result.scalars().all():
            await db.delete(sugg)

        await db.delete(source)
        await db.commit()

    await client.send_message(chat_id=chat_id, text="Undone ✓")


async def _handle_callback(update: TelegramUpdate) -> None:
    callback = update.callback_query
    data = callback.data
    chat_id = str(callback.message.chat.id) if callback.message else None
    message_id = callback.message.message_id if callback.message else None

    client = get_telegram_client()
    if client is None:
        return

    if not data or ":" not in data:
        await client.answer_callback_query(callback.id, text="Invalid action")
        return

    action, suggestion_id = data.split(":", 1)

    async with get_async_session() as db:
        # Find user by chat_id
        result = await db.execute(
            select(UserSettings).where(UserSettings.telegram_chat_id == chat_id)
        )
        settings = result.scalar_one_or_none()
        if settings is None:
            await client.answer_callback_query(callback.id, text="Account not linked")
            return

        suggestion = await get_suggestion(db, settings.user_id, suggestion_id)
        if suggestion is None:
            await client.answer_callback_query(callback.id, text="No longer available")
            return

        if suggestion.status != "pending":
            await client.answer_callback_query(
                callback.id, text=f"Already {suggestion.status}"
            )
            return

        if action == "approve":
            await approve_suggestion(db, suggestion)
            await db.commit()
            await client.answer_callback_query(callback.id, text="✓ Approved")
            if chat_id and message_id:
                await client.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=f"✓ <b>Approved</b> — {suggestion.body_text}",
                )
        elif action == "dismiss":
            await dismiss_suggestion(db, suggestion)
            await db.commit()
            await client.answer_callback_query(callback.id, text="✕ Dismissed")
            if chat_id and message_id:
                await client.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=f"✕ <s>{suggestion.body_text}</s>",
                )
        else:
            await client.answer_callback_query(callback.id, text="Unknown action")
```

- [ ] **Step 4: Add get_async_session helper to db module**

In `backend/app/core/db.py`, add a context manager for non-request DB sessions (used by webhook):

```python
from contextlib import asynccontextmanager

@asynccontextmanager
async def get_async_session():
    async with async_session() as session:
        yield session
```

Check what `db.py` already exports — adapt the import. The webhook handler needs its own session because it doesn't go through FastAPI's `Depends(get_db)`.

- [ ] **Step 5: Register router in main.py**

In `backend/app/main.py`, add conditional registration:

```python
from app.config import settings

# After other router registrations:
if settings.telegram_bot_token:
    from app.domains.telegram.router import router as telegram_router
    app.include_router(telegram_router)
```

- [ ] **Step 6: Run tests to verify they pass**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v -k "webhook"
```

Note: The webhook secret tests need `TELEGRAM_WEBHOOK_SECRET` set. Patch `app_settings` in the test or set it in conftest. For the tests to find the route, also set `TELEGRAM_BOT_TOKEN` in the test environment:

```python
@pytest.fixture(autouse=True)
def _enable_telegram(monkeypatch):
    monkeypatch.setattr("app.config.settings.telegram_bot_token", "fake-token")
    monkeypatch.setattr("app.config.settings.telegram_webhook_secret", "test-secret")
    monkeypatch.setattr("app.config.settings.telegram_bot_username", "TestBot")
```

Since the router is registered conditionally at import time, you may need to reload the app or register unconditionally in test mode. Alternative: always register the router but have the endpoint check the token and return 501 if unconfigured.

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/telegram/router.py backend/app/main.py \
  backend/app/core/db.py backend/tests/domains/test_telegram.py
git commit -m "feat(telegram): webhook router with inbound, callback, and /start handling"
```

---

## Task 9: Frontend — Telegram Link/Unlink in Settings

**Files:**
- Create: `frontend/src/components/TelegramLink.tsx`
- Modify: existing settings UI (or create a Settings page if none exists)

- [ ] **Step 1: Check if a Settings page exists; if not, determine where to embed the component**

From exploration: no `SettingsPage.tsx` exists. The settings endpoint exists at `/api/settings`. Options:
- Add to an existing page (e.g., as a section in the nav/profile area)
- Create a simple `/settings` page

Create `frontend/src/pages/Settings.tsx`:

```tsx
import { TelegramLink } from "../components/TelegramLink";

export default function Settings() {
  return (
    <div className="max-w-2xl mx-auto py-8 px-4">
      <h1 className="font-serif text-2xl text-text-primary mb-8">Settings</h1>
      <TelegramLink />
    </div>
  );
}
```

- [ ] **Step 2: Create TelegramLink component**

Create `frontend/src/components/TelegramLink.tsx`:

```tsx
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import api from "../api/client";

interface SettingsData {
  telegram_chat_id: string | null;
  telegram_linked: boolean;
}

async function fetchSettings(): Promise<SettingsData> {
  const res = await api.get("/settings");
  return res.data;
}

async function requestLink(): Promise<{ deep_link: string }> {
  const res = await api.post("/settings/telegram/link");
  return res.data;
}

async function requestUnlink(): Promise<void> {
  await api.post("/settings/telegram/unlink");
}

export function TelegramLink() {
  const queryClient = useQueryClient();

  const { data: settings, isLoading } = useQuery({
    queryKey: ["settings"],
    queryFn: fetchSettings,
    refetchInterval: 3000, // Poll for link completion
  });

  const linkMut = useMutation({
    mutationFn: requestLink,
    onSuccess: (data) => {
      window.open(data.deep_link, "_blank");
    },
  });

  const unlinkMut = useMutation({
    mutationFn: requestUnlink,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
  });

  if (isLoading) return <div className="text-text-muted">Loading...</div>;

  const linked = settings?.telegram_linked;

  return (
    <section className="border border-border-subtle rounded-lg p-5">
      <h2 className="font-sans text-sm font-medium text-text-primary mb-2">
        Telegram
      </h2>
      <p className="text-xs text-text-secondary mb-4">
        Link your Telegram account to capture logs on the go and receive notifications.
      </p>

      {linked ? (
        <div className="flex items-center gap-3">
          <span className="text-xs text-green-600 font-medium">✓ Connected</span>
          <button
            onClick={() => unlinkMut.mutate()}
            disabled={unlinkMut.isPending}
            className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip"
          >
            Unlink
          </button>
        </div>
      ) : (
        <button
          onClick={() => linkMut.mutate()}
          disabled={linkMut.isPending}
          className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover"
        >
          {linkMut.isPending ? "Opening..." : "Link Telegram"}
        </button>
      )}
    </section>
  );
}
```

- [ ] **Step 3: Add Settings route to App.tsx**

In `frontend/src/App.tsx`, add:

```tsx
import Settings from "./pages/Settings";

// In your routes:
<Route path="/settings" element={<Settings />} />
```

- [ ] **Step 4: Add Settings link to navigation**

In the nav component (`frontend/src/layouts/AppLayout.tsx`), add a Settings link alongside existing nav items:

```tsx
<NavLink to="/settings">Settings</NavLink>
```

- [ ] **Step 5: Test manually in browser**

```bash
cd frontend && npm run dev
```

Navigate to `http://localhost:5173/settings`. Verify:
- TelegramLink component renders
- "Link Telegram" button visible when unlinked
- Clicking it calls the API (will fail without backend running — that's fine for now)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/TelegramLink.tsx frontend/src/pages/Settings.tsx \
  frontend/src/App.tsx frontend/src/layouts/AppLayout.tsx
git commit -m "feat(telegram): settings page with Telegram link/unlink UI"
```

---

## Task 10: Makefile Target + Final Wiring

**Files:**
- Modify: `Makefile`
- Modify: `backend/app/core/db.py` (verify `get_async_session` works)

- [ ] **Step 1: Add telegram-setup target to Makefile**

Append to `Makefile`:

```makefile
.PHONY: telegram-setup

telegram-setup:
	@[ -n "$${TELEGRAM_BOT_TOKEN}" ] || (echo "Error: TELEGRAM_BOT_TOKEN not set"; exit 1)
	@[ -n "$${TELEGRAM_WEBHOOK_SECRET}" ] || (echo "Error: TELEGRAM_WEBHOOK_SECRET not set"; exit 1)
	@WEBHOOK_URL=$${WEBHOOK_URL:-"https://jarvis-ar.duckdns.org/webhook/telegram"} && \
	curl -s -X POST "https://api.telegram.org/bot$${TELEGRAM_BOT_TOKEN}/setWebhook" \
	  -d "url=$${WEBHOOK_URL}" \
	  -d "secret_token=$${TELEGRAM_WEBHOOK_SECRET}" \
	  -d "allowed_updates=[\"message\",\"callback_query\"]" | python3 -m json.tool
```

- [ ] **Step 2: Run lint to verify everything passes**

```bash
cd backend && . venv/bin/activate && ruff check . && ruff format --check .
cd frontend && npm run lint
```

Fix any lint errors.

- [ ] **Step 3: Run full test suite**

```bash
cd backend && . venv/bin/activate && pytest -v
```

Expected: All existing tests still pass, new telegram tests pass.

- [ ] **Step 4: Commit**

```bash
git add Makefile
git commit -m "feat(telegram): add telegram-setup Makefile target"
```

---

## Task 11: Integration Test (End-to-End)

**Files:**
- Test: `backend/tests/domains/test_telegram.py` (append)

- [ ] **Step 1: Write integration test for full inbound flow via webhook**

Append to `backend/tests/domains/test_telegram.py`:

```python
async def test_full_inbound_flow_via_webhook(client, db):
    """End-to-end: register user, link telegram, send message, verify auto-commit."""
    # Register user
    reg = await client.post(
        "/api/auth/register",
        json={"email": "e2e@test.com", "password": "secret123", "name": "E2E User"},  # pragma: allowlist secret
    )
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Get user settings (creates them)
    await client.get("/api/settings", headers=headers)

    # Manually link telegram (simulate completed deep-link)
    await client.patch(
        "/api/settings",
        json={"telegram_chat_id": "999111"},
        headers=headers,
    )

    # Simulate incoming telegram webhook with extraction mocked
    with patch("app.domains.telegram.inbound.ExtractionEngine") as MockEngine, \
         patch("app.domains.telegram.outbound.get_telegram_client") as mock_get_client, \
         patch("app.domains.telegram.router.get_telegram_client") as mock_router_client:

        mock_engine = MockEngine.return_value
        mock_engine.run = AsyncMock(return_value=FullExtractionResult(items=[
            ExtractedItem(type="task", body_text="Buy milk", parsed_data={"title": "Buy milk", "priority": 2})
        ]))

        mock_tg = AsyncMock()
        mock_get_client.return_value = mock_tg
        mock_router_client.return_value = mock_tg
        mock_tg.send_message = AsyncMock(return_value={"message_id": 1})

        response = await client.post(
            "/webhook/telegram",
            json={
                "update_id": 100,
                "message": {
                    "message_id": 50,
                    "chat": {"id": 999111, "type": "private"},
                    "from": {"id": 999111, "first_name": "E2E"},
                    "text": "Buy milk",
                    "date": 1715400000,
                },
            },
            headers={"X-Telegram-Bot-Api-Secret-Token": "test-secret"},
        )

    assert response.status_code == 200
```

- [ ] **Step 2: Run integration test**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py::test_full_inbound_flow_via_webhook -v
```

Expected: PASS

- [ ] **Step 3: Write integration test for callback (approve via Telegram)**

Append to `backend/tests/domains/test_telegram.py`:

```python
async def test_callback_approve_via_telegram(client, db):
    """Approve a suggestion via Telegram inline button."""
    reg = await client.post(
        "/api/auth/register",
        json={"email": "cb@test.com", "password": "secret123", "name": "CB User"},  # pragma: allowlist secret
    )
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    await client.get("/api/settings", headers=headers)
    await client.patch(
        "/api/settings",
        json={"telegram_chat_id": "444555"},
        headers=headers,
    )

    # Create a pending suggestion via API
    from app.domains.suggestions.models import Suggestion
    from app.core.models import User
    user_result = await db.execute(select(User).where(User.email == "cb@test.com"))
    user = user_result.scalar_one()

    suggestion = Suggestion(
        user_id=user.id,
        type="task",
        body_text="Test task",
        parsed_data={"title": "Test task", "priority": 3},
        status="pending",
    )
    db.add(suggestion)
    await db.flush()
    sugg_id = suggestion.id

    with patch("app.domains.telegram.router.get_telegram_client") as mock_router_client:
        mock_tg = AsyncMock()
        mock_router_client.return_value = mock_tg
        mock_tg.answer_callback_query = AsyncMock(return_value=True)
        mock_tg.edit_message_text = AsyncMock(return_value={"message_id": 1})

        response = await client.post(
            "/webhook/telegram",
            json={
                "update_id": 200,
                "callback_query": {
                    "id": "cb-id-1",
                    "from": {"id": 444555, "first_name": "CB"},
                    "message": {
                        "message_id": 77,
                        "chat": {"id": 444555, "type": "private"},
                        "from": {"id": 99, "first_name": "Bot"},
                        "text": "suggestion text",
                        "date": 1715400000,
                    },
                    "data": f"approve:{sugg_id}",
                },
            },
            headers={"X-Telegram-Bot-Api-Secret-Token": "test-secret"},
        )

    assert response.status_code == 200
    # Verify suggestion was approved
    await db.refresh(suggestion)
    assert suggestion.status == "approved"
```

- [ ] **Step 4: Run all telegram tests**

```bash
cd backend && . venv/bin/activate && pytest tests/domains/test_telegram.py -v
```

Expected: All PASS

- [ ] **Step 5: Commit**

```bash
git add backend/tests/domains/test_telegram.py
git commit -m "test(telegram): integration tests for full inbound + callback flows"
```

---

## Task 12: Documentation + Final Polish

**Files:**
- Modify: `CLAUDE.md` (root)
- Modify: `.env.example`

- [ ] **Step 1: Update root CLAUDE.md**

Add to the "Key Patterns" section:

```markdown
- Telegram bot: webhook at /webhook/telegram, auto-commits extractions, mirrors bell outbound
- Telegram config: TELEGRAM_BOT_TOKEN + TELEGRAM_BOT_USERNAME + TELEGRAM_WEBHOOK_SECRET in .env
```

- [ ] **Step 2: Run full test suite one final time**

```bash
make test
```

Expected: All backend + frontend tests pass.

- [ ] **Step 3: Run lint**

```bash
make lint
```

Expected: Clean.

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: add telegram bot to CLAUDE.md key patterns"
```

---

## Implementation Notes

**Conditional registration caveat (Task 8):** The router is registered at import time based on `settings.telegram_bot_token`. For tests, either:
- Always register the route but return 501 if token is empty (simpler for testing)
- Use a monkeypatch fixture that sets the token before the test client is created

The "always register, check at runtime" approach is recommended — it avoids import-time conditionals and makes testing straightforward.

**Materializer reuse (Task 6):** The inbound service creates a `Suggestion` row with `status="approved"` and passes it to the materializer. This means Telegram-committed items DO appear in the suggestions table (as already-approved records). This is intentional — it provides audit trail and the `/undo` command can find them.

**DB session in webhook (Task 8):** The webhook doesn't use FastAPI's `Depends(get_db)` because it's not an authenticated endpoint. It uses `get_async_session()` context manager directly. Ensure this helper exists in `core/db.py`.
