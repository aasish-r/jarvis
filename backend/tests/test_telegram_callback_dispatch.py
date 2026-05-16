from contextlib import asynccontextmanager

import pytest


@pytest.mark.asyncio
async def test_callback_act_dispatches_pending(client, db, fake_gcs, monkeypatch):
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.tasks.models import Task
    from app.domains.telegram import pending_actions

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")

    @asynccontextmanager
    async def _mock_get_session():
        yield db

    monkeypatch.setattr("app.domains.telegram.router.get_async_session", _mock_get_session)

    u = User(email="cb@e.com", password_hash="x", name="CB")
    db.add(u)
    await db.flush()
    db.add(UserSettings(user_id=u.id, telegram_chat_id="900"))
    await db.flush()
    t = Task(user_id=u.id, title="t1", status="confirmed")
    db.add(t)
    await db.flush()

    p = await pending_actions.create(
        db,
        user_id=u.id,
        payload={"action": "complete"},
        staged_attachment_ids=[],
        chat_id="900",
        telegram_message_id=999,
        ttl_seconds=3600,
    )

    from app.domains.telegram import outbound

    class _NopClient:
        async def send_message(self, **_):
            return {"message_id": 1}

        async def answer_callback_query(self, *_, **__):
            return True

        async def edit_message_text(self, **_):
            return True

    nop = _NopClient()
    monkeypatch.setattr(outbound, "_client", nop)
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: nop)
    monkeypatch.setattr("app.domains.telegram.router.get_telegram_client", lambda: nop)

    payload = {
        "update_id": 1,
        "callback_query": {
            "id": "abc",
            "message": {
                "message_id": 1000,
                "date": 0,
                "chat": {"id": 900, "type": "private"},
            },
            "data": f"act:{p.id}:{t.id}",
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
    # Pending row should be cleared
    assert await pending_actions.get(db, p.id) is None
