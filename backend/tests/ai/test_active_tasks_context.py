import pytest


@pytest.mark.asyncio
async def test_active_tasks_returns_non_terminal_capped(db, sample_user):
    from app.ai.active_tasks_context import get_active_tasks_context
    from app.domains.tasks.models import Task

    for i in range(3):
        db.add(Task(user_id=sample_user.id, title=f"t{i}", status="confirmed"))
    db.add(Task(user_id=sample_user.id, title="done-one", status="done"))
    await db.flush()

    ctx = await get_active_tasks_context(db, sample_user.id, limit=10)
    titles = [c["title"] for c in ctx]
    assert "done-one" not in titles
    assert len(ctx) == 3
