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


@pytest.mark.asyncio
async def test_webhook_reply_cross_user_does_not_act(client, db, fake_gcs, monkeypatch):
    """A reply from user A on an outbound row owned by user B must not act on the task."""
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.tasks.models import Task
    from app.domains.telegram import outbound, outbound_messages

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")

    @asynccontextmanager
    async def _mock_get_session():
        yield db

    monkeypatch.setattr("app.domains.telegram.router.get_async_session", _mock_get_session)

    # User B owns the task + outbound row, on chat 999 (a different chat).
    user_b = User(email="b@e.com", password_hash="x", name="B")
    db.add(user_b)
    await db.flush()
    db.add(UserSettings(user_id=user_b.id, telegram_chat_id="999"))
    task_b = Task(user_id=user_b.id, title="B's task", status="confirmed")
    db.add(task_b)
    await db.flush()
    await outbound_messages.record(
        db,
        user_id=user_b.id,
        chat_id="999",
        message_id=77,
        task_id=task_b.id,
    )

    # User A writes from chat 123, but constructs a reply pointing at message_id 77.
    # outbound_messages.lookup is keyed by (chat_id, message_id), so a different
    # chat_id should already miss; we additionally exercise the same-chat-but-different-
    # user defense by recording the row under the same chat A uses.
    user_a = User(email="a@e.com", password_hash="x", name="A")
    db.add(user_a)
    await db.flush()
    db.add(UserSettings(user_id=user_a.id, telegram_chat_id="123"))
    await db.flush()

    # Record a row on chat 123 / message 88 attributed to user_b (cross-user).
    await outbound_messages.record(
        db,
        user_id=user_b.id,
        chat_id="123",
        message_id=88,
        task_id=task_b.id,
    )
    await db.flush()

    sent_messages: list[dict] = []

    class _CapturingClient:
        async def send_message(self, **kw):
            sent_messages.append(kw)
            return {"message_id": 1}

        async def get_file(self, file_id):
            return None

        async def download_file(self, file_path):  # pragma: no cover
            return b""

    nop = _CapturingClient()
    monkeypatch.setattr(outbound, "_client", nop)
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: nop)
    monkeypatch.setattr("app.domains.telegram.router.get_telegram_client", lambda: nop)

    # Ensure the free-form fall-through doesn't actually run extraction.
    from unittest.mock import AsyncMock

    monkeypatch.setattr(
        "app.domains.telegram.router.process_message",
        AsyncMock(return_value={"committed": 0, "journal_appended": True, "items": []}),
    )

    payload = {
        "update_id": 2,
        "message": {
            "message_id": 200,
            "date": 0,
            "chat": {"id": 123, "type": "private"},
            "text": "done",
            "reply_to_message": {
                "message_id": 88,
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
    # B's task must not have been modified by A.
    await db.refresh(task_b)
    assert task_b.status == "confirmed"
    # No "Task done" / action confirmation should have been sent.
    confirmations = [m for m in sent_messages if "done" in (m.get("text") or "").lower()]
    assert confirmations == []


@pytest.mark.asyncio
async def test_webhook_reply_to_deleted_task_returns_deleted_message(
    client, db, fake_gcs, monkeypatch
):
    """If the task referenced by an outbound row was deleted, the user must be told."""
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.tasks.models import Task
    from app.domains.telegram import outbound, outbound_messages

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")

    @asynccontextmanager
    async def _mock_get_session():
        yield db

    monkeypatch.setattr("app.domains.telegram.router.get_async_session", _mock_get_session)

    u = User(email="del@e.com", password_hash="x", name="D")
    db.add(u)
    await db.flush()
    db.add(UserSettings(user_id=u.id, telegram_chat_id="321"))
    t = Task(user_id=u.id, title="ghost", status="confirmed")
    db.add(t)
    await db.flush()
    await outbound_messages.record(
        db,
        user_id=u.id,
        chat_id="321",
        message_id=55,
        task_id=t.id,
    )
    await db.flush()

    # Now delete the task between send and reply.
    await db.delete(t)
    await db.flush()

    sent_messages: list[dict] = []

    class _CapturingClient:
        async def send_message(self, **kw):
            sent_messages.append(kw)
            return {"message_id": 1}

        async def get_file(self, file_id):
            return None

        async def download_file(self, file_path):  # pragma: no cover
            return b""

    nop = _CapturingClient()
    monkeypatch.setattr(outbound, "_client", nop)
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: nop)
    monkeypatch.setattr("app.domains.telegram.router.get_telegram_client", lambda: nop)

    payload = {
        "update_id": 3,
        "message": {
            "message_id": 300,
            "date": 0,
            "chat": {"id": 321, "type": "private"},
            "text": "done",
            "reply_to_message": {
                "message_id": 55,
                "date": 0,
                "chat": {"id": 321, "type": "private"},
            },
        },
    }
    r = await client.post(
        "/webhook/telegram",
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
    )
    assert r.status_code == 200
    assert any("That task was deleted." in (m.get("text") or "") for m in sent_messages)


@pytest.mark.asyncio
async def test_webhook_extraction_failure_warns_user_instead_of_silent_noted(
    client, db, fake_gcs, monkeypatch
):
    """Regression for prod 2026-05-28: a deepseek timeout dropped a meal log
    to a silent journal append. The user got "Noted ✓" identical to a real
    successful log and never knew the meal wasn't captured. Inbound now
    returns `error=True` and the router must send a clear warning."""
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.telegram import outbound

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")

    @asynccontextmanager
    async def _mock_get_session():
        yield db

    monkeypatch.setattr("app.domains.telegram.router.get_async_session", _mock_get_session)

    u = User(email="timeout@e.com", password_hash="x", name="TO")
    db.add(u)
    await db.flush()
    db.add(UserSettings(user_id=u.id, telegram_chat_id="9090"))
    await db.flush()

    sent_messages: list[dict] = []

    class _CapturingClient:
        async def send_message(self, **kw):
            sent_messages.append(kw)
            return {"message_id": 1}

        async def get_file(self, file_id):
            return None

        async def download_file(self, file_path):  # pragma: no cover
            return b""

    nop = _CapturingClient()
    monkeypatch.setattr(outbound, "_client", nop)
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: nop)
    monkeypatch.setattr("app.domains.telegram.router.get_telegram_client", lambda: nop)

    # Simulate the prod failure: extraction raises after retries exhausted.
    async def _boom(*a, **kw):
        raise RuntimeError("LLM timeout after retries")

    monkeypatch.setattr(
        "app.domains.telegram.inbound.ExtractionEngine.run",
        _boom,
    )

    payload = {
        "update_id": 7,
        "message": {
            "message_id": 700,
            "date": 0,
            "chat": {"id": 9090, "type": "private"},
            "text": "Had 400g watermelon pulp for evening snack",
        },
    }
    r = await client.post(
        "/webhook/telegram",
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
    )
    assert r.status_code == 200

    # User MUST NOT see the success acknowledgement; they MUST see a warning
    # so they can resend the message.
    texts = [m.get("text") or "" for m in sent_messages]
    assert all(t.strip() != "Noted ✓" for t in texts), texts
    assert any("couldn't auto-process" in t.lower() for t in texts), texts
