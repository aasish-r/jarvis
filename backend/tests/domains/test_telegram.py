from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.domains.settings.models import UserSettings
from app.domains.telegram.client import TelegramClient
from app.domains.telegram.models import TelegramLinkToken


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
