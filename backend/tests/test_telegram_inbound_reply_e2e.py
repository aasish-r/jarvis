from contextlib import asynccontextmanager

import pytest


@pytest.mark.asyncio
async def test_webhook_reply_to_task_marks_done(client, db, fake_gcs, monkeypatch):
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.tasks.models import Task
    from app.domains.telegram import outbound, outbound_messages

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")

    # Patch get_async_session in router to use the test session
    @asynccontextmanager
    async def _mock_get_session():
        yield db

    monkeypatch.setattr("app.domains.telegram.router.get_async_session", _mock_get_session)

    u = User(email="tg@e.com", password_hash="x", name="TG")
    db.add(u)
    await db.flush()
    s = UserSettings(user_id=u.id, telegram_chat_id="123")
    db.add(s)
    await db.flush()
    t = Task(user_id=u.id, title="Pick up dry cleaning", status="confirmed")
    db.add(t)
    await db.flush()
    await outbound_messages.record(
        db,
        user_id=u.id,
        chat_id="123",
        message_id=99,
        task_id=t.id,
    )
    await db.flush()

    class _NopClient:
        async def send_message(self, **_):
            return {"message_id": 1}

        async def get_file(self, file_id):
            return None

        async def download_file(self, file_path):  # pragma: no cover
            return b""

    nop = _NopClient()
    monkeypatch.setattr(outbound, "_client", nop)
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: nop)
    monkeypatch.setattr("app.domains.telegram.router.get_telegram_client", lambda: nop)

    payload = {
        "update_id": 1,
        "message": {
            "message_id": 100,
            "date": 0,
            "chat": {"id": 123, "type": "private"},
            "text": "done",
            "reply_to_message": {
                "message_id": 99,
                "date": 0,
                "chat": {"id": 123, "type": "private"},
            },
        },
    }
    r = await client.post(
        "/webhook/telegram",
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
    )
    assert r.status_code == 200
    await db.refresh(t)
    assert t.status == "done"
