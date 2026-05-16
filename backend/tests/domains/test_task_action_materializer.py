import pytest


@pytest.mark.asyncio
async def test_task_action_materializer_high_confidence_dispatches(db, sample_user, fake_gcs):
    from app.domains.suggestions.models import Suggestion
    from app.domains.suggestions.service import materialize_task_action_high_conf
    from app.domains.tasks.models import Task

    t = Task(user_id=sample_user.id, title="x", status="confirmed")
    db.add(t)
    await db.flush()

    s = Suggestion(
        user_id=sample_user.id,
        type="task_action",
        body_text="done with x",
        parsed_data={
            "action": "complete",
            "target_task_id": t.id,
            "target_confidence": 0.95,
            "candidate_task_ids": [t.id],
        },
        status="approved",
    )
    db.add(s)
    await db.flush()

    result = await materialize_task_action_high_conf(db, sample_user.id, s)
    assert result is True  # dispatched
    await db.refresh(t)
    assert t.status == "done"
