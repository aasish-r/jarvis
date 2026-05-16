import pytest


@pytest.mark.asyncio
async def test_create_and_load_pending(db, sample_user):
    from app.domains.telegram import pending_actions

    p = await pending_actions.create(
        db,
        user_id=sample_user.id,
        payload={"action": "complete", "candidate_task_ids": ["t1", "t2"]},
        staged_attachment_ids=[],
        chat_id="123",
        telegram_message_id=99,
        ttl_seconds=3600,
    )
    loaded = await pending_actions.get(db, p.id)
    assert loaded.id == p.id
    assert loaded.payload["action"] == "complete"


@pytest.mark.asyncio
async def test_expired_returns_none(db, sample_user):
    from datetime import UTC, datetime, timedelta

    from app.domains.telegram import pending_actions

    p = await pending_actions.create(
        db,
        user_id=sample_user.id,
        payload={"action": "complete"},
        staged_attachment_ids=[],
        chat_id="123",
        telegram_message_id=99,
        ttl_seconds=3600,
    )
    p.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.flush()
    loaded = await pending_actions.get_active(db, p.id)
    assert loaded is None


@pytest.mark.asyncio
async def test_delete_clears_row(db, sample_user):
    from app.domains.telegram import pending_actions

    p = await pending_actions.create(
        db,
        user_id=sample_user.id,
        payload={"action": "complete"},
        staged_attachment_ids=[],
        chat_id="x",
        telegram_message_id=1,
        ttl_seconds=3600,
    )
    await pending_actions.delete(db, p.id)
    loaded = await pending_actions.get(db, p.id)
    assert loaded is None
