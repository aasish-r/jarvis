import pytest


@pytest.mark.asyncio
async def test_low_confidence_creates_pending_action_with_buttons(
    db, sample_user, fake_gcs, monkeypatch
):
    """When the extractor returns a task_action with confidence < 0.75 and multiple
    candidates, we stage a PendingTelegramAction and the bot would render inline keys."""

    from app.domains.suggestions.models import Suggestion
    from app.domains.suggestions.service import materialize_task_action_high_conf
    from app.domains.tasks.models import Task
    from app.domains.telegram.inbound_disambiguation import stage_pending_action

    t1 = Task(user_id=sample_user.id, title="redesign", status="confirmed")
    t2 = Task(user_id=sample_user.id, title="redesign sprint", status="confirmed")
    db.add_all([t1, t2])
    await db.flush()

    s = Suggestion(
        user_id=sample_user.id,
        type="task_action",
        body_text="budget is 10k",
        parsed_data={
            "action": "comment",
            "target_task_id": None,
            "target_confidence": 0.4,
            "candidate_task_ids": [t1.id, t2.id],
            "body": "budget is 10k",
        },
        status="approved",
    )
    db.add(s)
    await db.flush()

    dispatched = await materialize_task_action_high_conf(db, sample_user.id, s)
    assert dispatched is False

    pending = await stage_pending_action(
        db,
        user_id=sample_user.id,
        suggestion=s,
        chat_id="123",
        telegram_message_id=42,
        candidate_titles={t1.id: t1.title, t2.id: t2.title},
        staged_attachment_ids=[],
    )
    assert pending["pending_id"]
    keyboard = pending["reply_markup"]
    cb_data = [btn["callback_data"] for row in keyboard["inline_keyboard"] for btn in row]
    assert any(d.startswith("act:") for d in cb_data)
    assert any(d == f"actcancel:{pending['pending_id']}" for d in cb_data)
