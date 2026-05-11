from datetime import datetime, timedelta

from app.domains.settings.models import UserSettings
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
