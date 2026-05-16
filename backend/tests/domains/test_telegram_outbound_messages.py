import pytest


@pytest.mark.asyncio
async def test_record_and_lookup_outbound(db, sample_user):
    from app.domains.tasks.models import Task
    from app.domains.telegram import outbound_messages

    t = Task(user_id=sample_user.id, title="x")
    db.add(t)
    await db.flush()

    await outbound_messages.record(
        db,
        user_id=sample_user.id,
        chat_id="123",
        message_id=42,
        task_id=t.id,
    )
    found = await outbound_messages.lookup(db, chat_id="123", message_id=42)
    assert found is not None
    assert found.task_id == t.id
    assert found.user_id == sample_user.id


@pytest.mark.asyncio
async def test_lookup_miss_returns_none(db):
    from app.domains.telegram import outbound_messages

    found = await outbound_messages.lookup(db, chat_id="x", message_id=999)
    assert found is None
