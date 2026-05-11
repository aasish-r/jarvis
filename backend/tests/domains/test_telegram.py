from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import select

from app.ai.schemas import ExtractedItem, FullExtractionResult
from app.core.models import User
from app.domains.journal.service import append_entry, get_entry, upsert_entry
from app.domains.settings.models import UserSettings
from app.domains.telegram.client import TelegramClient
from app.domains.telegram.inbound import process_message
from app.domains.telegram.linking import complete_linking, generate_link_token
from app.domains.telegram.models import TelegramLinkToken
from app.domains.telegram.schemas import TelegramUpdate


async def test_link_token_model(db):
    """TelegramLinkToken can be created and queried."""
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
    user = User(email="tg2@test.com", password_hash="x", name="TG User 2")
    db.add(user)
    await db.flush()

    settings = UserSettings(user_id=user.id, telegram_chat_id="12345678")
    db.add(settings)
    await db.flush()

    assert settings.telegram_chat_id == "12345678"


# --- Telegram Client Tests ---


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


# --- Telegram Webhook Schema Tests ---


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


# --- Account Linking Tests ---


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
    user = await _create_user(db, email="link2@test.com")
    token = await generate_link_token(db, user.id)
    result = await complete_linking(db, token, chat_id="777888")
    assert result is not None
    assert result.telegram_chat_id == "777888"


async def test_complete_linking_expired_token(db):
    user = await _create_user(db, email="link3@test.com")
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


# --- Journal Append Tests ---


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


# --- Inbound Message Processing Tests ---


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

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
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

    with patch("app.domains.telegram.inbound.ExtractionEngine") as mock_engine_cls:
        mock_engine = mock_engine_cls.return_value
        mock_engine.run = AsyncMock(return_value=extracted)

        result = await process_message(db, user.id, "this work is hard", message_id=43, chat_id="55556")

    assert result["committed"] == 0
    assert result["journal_appended"] is True

    # Verify journal entry exists
    entry = await get_entry(db, user.id, date.today())
    assert "this work is hard" in entry.content
