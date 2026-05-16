from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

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


@pytest.mark.asyncio
async def test_callback_act_rejects_chat_id_mismatch(client, db, fake_gcs, monkeypatch):
    """A callback whose chat.id != pending.chat_id must NOT consume the row
    or dispatch the action. This protects against an unauthorized chat
    being able to apply actions for a pending_id staged from another chat.
    """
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

    # Spy on apply_task_action to assert it isn't called.
    apply_spy = AsyncMock()
    monkeypatch.setattr("app.domains.telegram.router.apply_task_action", apply_spy)

    u = User(email="cb_mismatch@e.com", password_hash="x", name="CB")
    db.add(u)
    await db.flush()
    db.add(UserSettings(user_id=u.id, telegram_chat_id="900"))
    await db.flush()
    t = Task(user_id=u.id, title="t1", status="confirmed")
    db.add(t)
    await db.flush()

    # Pending was staged for chat_id="900"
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

    # Callback arrives from a DIFFERENT chat (123 vs 900).
    payload = {
        "update_id": 1,
        "callback_query": {
            "id": "abc",
            "message": {
                "message_id": 1000,
                "date": 0,
                "chat": {"id": 123, "type": "private"},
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
    # Task must NOT have been touched.
    await db.refresh(t)
    assert t.status == "confirmed"
    # apply_task_action must NOT have been invoked.
    apply_spy.assert_not_awaited()
    # Pending row must still exist (not consumed) so the legitimate chat
    # can still act on it.
    still_there = await pending_actions.get(db, p.id)
    assert still_there is not None


@pytest.mark.asyncio
async def test_consume_returns_row_only_once(db, sample_user):
    """consume() is the atomic gate that prevents two concurrent act:
    callbacks from both dispatching apply_task_action. Calling it twice
    on the same pending_id must return the row exactly once.
    """
    from app.domains.telegram import pending_actions

    p = await pending_actions.create(
        db,
        user_id=sample_user.id,
        payload={"action": "complete"},
        staged_attachment_ids=[],
        chat_id="900",
        telegram_message_id=1,
        ttl_seconds=3600,
    )

    first = await pending_actions.consume(db, pending_id=p.id)
    second = await pending_actions.consume(db, pending_id=p.id)

    assert first is not None
    assert first.id == p.id
    assert second is None
    # Row is fully gone after the first consume.
    assert await pending_actions.get(db, p.id) is None


@pytest.mark.asyncio
async def test_callback_act_uses_consume_gate(client, db, fake_gcs, monkeypatch):
    """Even if the router is invoked twice for the same pending_id (e.g. a
    Telegram retry double-fires), apply_task_action should only run once.
    The atomic consume gate ensures the second invocation finds the row gone.
    """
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

    apply_spy = AsyncMock(return_value={"action": "complete"})
    monkeypatch.setattr("app.domains.telegram.router.apply_task_action", apply_spy)

    u = User(email="cb_race@e.com", password_hash="x", name="CB")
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

    # Fire the same callback twice (sequentially — the shared `db` session
    # makes a true asyncio.gather race nondeterministic, but the consume
    # gate is what we're verifying).
    r1 = await client.post(
        "/webhook/telegram",
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
    )
    r2 = await client.post(
        "/webhook/telegram",
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200

    # apply_task_action must be called exactly once across both deliveries.
    assert apply_spy.await_count == 1, f"expected exactly one dispatch, got {apply_spy.await_count}"
