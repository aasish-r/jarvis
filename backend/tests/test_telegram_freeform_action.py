from contextlib import asynccontextmanager

import pytest


@pytest.mark.asyncio
async def test_freeform_high_conf_action_auto_dispatches(client, db, fake_gcs, monkeypatch):
    """Stub the extraction engine to return a high-confidence task_action and assert
    the task moves to done."""
    from app.config import settings
    from app.core.models import User
    from app.domains.settings.models import UserSettings
    from app.domains.tasks.models import Task

    monkeypatch.setattr(settings, "telegram_webhook_secret", "secret")

    @asynccontextmanager
    async def _mock_get_session():
        yield db

    monkeypatch.setattr("app.domains.telegram.router.get_async_session", _mock_get_session)
    u = User(email="ff@e.com", password_hash="x", name="FF")
    db.add(u)
    await db.flush()
    db.add(UserSettings(user_id=u.id, telegram_chat_id="500"))
    await db.flush()
    t = Task(user_id=u.id, title="Pick up dry cleaning", status="confirmed")
    db.add(t)
    await db.flush()

    from app.ai.extraction import ExtractionEngine
    from app.ai.schemas import ExtractedItem, FullExtractionResult

    async def fake_run(self, text, *, db=None, user_id=None, goals=None, today=None):
        return FullExtractionResult(
            items=[
                ExtractedItem(
                    type="task_action",
                    body_text=text,
                    parsed_data={
                        "action": "complete",
                        "target_task_id": t.id,
                        "target_confidence": 0.95,
                        "candidate_task_ids": [t.id],
                    },
                    confidence=0.9,
                )
            ]
        )

    monkeypatch.setattr(ExtractionEngine, "run", fake_run)

    from app.domains.telegram import outbound

    class _NopClient:
        async def send_message(self, **_):
            return {"message_id": 1}

        async def get_file(self, file_id):
            return None

    nop = _NopClient()
    monkeypatch.setattr(outbound, "_client", nop)
    monkeypatch.setattr(outbound, "get_telegram_client", lambda: nop)
    monkeypatch.setattr("app.domains.telegram.router.get_telegram_client", lambda: nop)

    payload = {
        "update_id": 1,
        "message": {
            "message_id": 200,
            "date": 0,
            "chat": {"id": 500, "type": "private"},
            "text": "mark pick up dry cleaning as done",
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
