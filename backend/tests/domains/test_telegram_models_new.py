import pytest


@pytest.mark.asyncio
async def test_task_outbound_message_columns(db, sample_user):
    from app.domains.telegram.outbound_models import TaskOutboundMessage

    m = TaskOutboundMessage(
        user_id=sample_user.id,
        chat_id="123",
        message_id=42,
        task_id="task-x",
    )
    db.add(m)
    await db.flush()
    assert m.id
    assert m.created_at


@pytest.mark.asyncio
async def test_pending_telegram_action_columns(db, sample_user):
    from datetime import UTC, datetime, timedelta

    from app.domains.telegram.pending_actions_models import PendingTelegramAction

    p = PendingTelegramAction(
        user_id=sample_user.id,
        payload={"action": "complete", "candidate_task_ids": ["t1", "t2"]},
        staged_attachment_ids=[],
        chat_id="123",
        telegram_message_id=99,
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    db.add(p)
    await db.flush()
    assert p.id
    assert p.payload["action"] == "complete"
