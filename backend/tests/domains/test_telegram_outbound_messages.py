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


@pytest.mark.asyncio
async def test_record_is_idempotent_on_retry(db, sample_user):
    """Webhook retries must not insert duplicate (chat_id, message_id) rows."""
    from sqlalchemy import select

    from app.domains.tasks.models import Task
    from app.domains.telegram import outbound_messages
    from app.domains.telegram.outbound_models import TaskOutboundMessage

    t = Task(user_id=sample_user.id, title="x")
    db.add(t)
    await db.flush()

    first = await outbound_messages.record(
        db,
        user_id=sample_user.id,
        chat_id="555",
        message_id=77,
        task_id=t.id,
    )
    second = await outbound_messages.record(
        db,
        user_id=sample_user.id,
        chat_id="555",
        message_id=77,
        task_id=t.id,
    )

    assert first.id == second.id

    # Lookup must still return exactly one row.
    found = await outbound_messages.lookup(db, chat_id="555", message_id=77)
    assert found is not None
    assert found.task_id == t.id

    rows = await db.execute(
        select(TaskOutboundMessage).where(
            TaskOutboundMessage.chat_id == "555",
            TaskOutboundMessage.message_id == 77,
        )
    )
    assert len(rows.scalars().all()) == 1
