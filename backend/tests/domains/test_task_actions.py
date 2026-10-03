import pytest


@pytest.fixture
async def sample_task(db, sample_user):
    from app.domains.tasks.models import Task

    t = Task(user_id=sample_user.id, title="Pick up dry cleaning", status="confirmed")
    db.add(t)
    await db.flush()
    return t


async def test_apply_complete_action(db, sample_user, sample_task):
    from app.domains.tasks.actions import apply_task_action

    result = await apply_task_action(
        db,
        sample_user.id,
        action="complete",
        target_task_id=sample_task.id,
        confidence=1.0,
        auto_applied=True,
        payload={},
    )
    assert result["action"] == "complete"
    await db.refresh(sample_task)
    assert sample_task.status == "done"


async def test_apply_skip_action_with_reason(db, sample_user, sample_task):
    from app.domains.tasks.actions import apply_task_action

    await apply_task_action(
        db,
        sample_user.id,
        action="skip",
        target_task_id=sample_task.id,
        confidence=0.9,
        auto_applied=True,
        payload={"skip_reason": "too busy"},
    )
    await db.refresh(sample_task)
    assert sample_task.status == "skipped"


async def test_apply_defer_action(db, sample_user, sample_task):
    from datetime import date, timedelta

    from app.domains.tasks.actions import apply_task_action

    target = date.today() + timedelta(days=3)
    await apply_task_action(
        db,
        sample_user.id,
        action="defer",
        target_task_id=sample_task.id,
        confidence=0.9,
        auto_applied=True,
        payload={"defer_until": target.isoformat(), "defer_reason": "rain"},
    )
    await db.refresh(sample_task)
    assert sample_task.scheduled_date == target


async def test_apply_schedule_action(db, sample_user, sample_task):
    from datetime import date, time, timedelta

    from app.domains.tasks.actions import apply_task_action

    target = date.today() + timedelta(days=1)
    await apply_task_action(
        db,
        sample_user.id,
        action="schedule",
        target_task_id=sample_task.id,
        confidence=0.9,
        auto_applied=True,
        payload={"schedule_date": target.isoformat(), "schedule_time": "09:00:00"},
    )
    await db.refresh(sample_task)
    assert sample_task.scheduled_date == target
    assert sample_task.scheduled_time == time(9, 0)


async def test_apply_comment_action(db, sample_user, sample_task):
    from app.domains.tasks.actions import apply_task_action

    await apply_task_action(
        db,
        sample_user.id,
        action="comment",
        target_task_id=sample_task.id,
        confidence=0.9,
        auto_applied=True,
        payload={"body": "budget is 10k", "source": "ai", "attachment_ids": []},
    )
    from sqlalchemy import select

    from app.domains.comments.models import TaskComment

    rows = (
        (await db.execute(select(TaskComment).where(TaskComment.task_id == sample_task.id)))
        .scalars()
        .all()
    )
    assert len(list(rows)) == 1


async def test_unknown_action_raises(db, sample_user, sample_task):
    from app.domains.tasks.actions import apply_task_action

    with pytest.raises(ValueError):
        await apply_task_action(
            db,
            sample_user.id,
            action="bogus",
            target_task_id=sample_task.id,
            confidence=0.9,
            auto_applied=True,
            payload={},
        )


async def test_audit_log_written(db, sample_user, sample_task):
    from sqlalchemy import select

    from app.domains.audit.models import AiAuditLog
    from app.domains.tasks.actions import apply_task_action

    await apply_task_action(
        db,
        sample_user.id,
        action="complete",
        target_task_id=sample_task.id,
        confidence=0.9,
        auto_applied=True,
        payload={},
    )
    rows = (
        (await db.execute(select(AiAuditLog).where(AiAuditLog.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    rows = list(rows)
    assert len(rows) >= 1
    last = rows[-1]
    assert last.action_type == "task_action:complete"
    assert last.output_data["target_task_id"] == sample_task.id
    assert "payload" in last.output_data


async def test_schedule_without_date_raises(db, sample_user, sample_task):
    from app.domains.tasks.actions import apply_task_action

    with pytest.raises(ValueError, match="schedule_date"):
        await apply_task_action(
            db,
            sample_user.id,
            action="schedule",
            target_task_id=sample_task.id,
            confidence=0.9,
            auto_applied=True,
            payload={},
        )


# --- The shared Task Filter and bulk domain functions (#109 / #110) ----------


async def test_task_filter_ids_match_only_the_named_tasks(db, sample_user):
    from app.domains.tasks.models import Task
    from app.domains.tasks.schemas import TaskFilter
    from app.domains.tasks.service import list_matching_tasks

    a = Task(user_id=sample_user.id, title="A", status="confirmed", priority=1)
    b = Task(user_id=sample_user.id, title="B", status="confirmed", priority=1)
    c = Task(user_id=sample_user.id, title="C", status="confirmed", priority=5)
    db.add_all([a, b, c])
    await db.flush()

    matched = await list_matching_tasks(db, sample_user.id, TaskFilter(ids=[a.id, c.id]))

    assert {task.id for task in matched} == {a.id, c.id}


async def test_task_filter_ids_compose_with_other_predicates(db, sample_user):
    from app.domains.tasks.models import Task
    from app.domains.tasks.schemas import TaskFilter
    from app.domains.tasks.service import count_matching_tasks

    a = Task(user_id=sample_user.id, title="A", status="confirmed", priority=1)
    b = Task(user_id=sample_user.id, title="B", status="confirmed", priority=5)
    db.add_all([a, b])
    await db.flush()

    assert (
        await count_matching_tasks(db, sample_user.id, TaskFilter(ids=[a.id, b.id], priority=1))
        == 1
    )
    # An explicit empty selection is a real predicate, not an absent one.
    assert await count_matching_tasks(db, sample_user.id, TaskFilter(ids=[])) == 0


async def test_bulk_complete_domain_function_completes_every_task(db, sample_user):
    from app.domains.tasks.models import Task
    from app.domains.tasks.service import complete_tasks, list_matching_tasks

    a = Task(user_id=sample_user.id, title="A", status="confirmed")
    b = Task(user_id=sample_user.id, title="B", status="confirmed")
    db.add_all([a, b])
    await db.flush()

    tasks = await list_matching_tasks(db, sample_user.id)
    await complete_tasks(db, tasks)

    assert a.status == "done"
    assert b.status == "done"


# --- The create seam: `_handle_create` owns the create rules ---------------


async def test_apply_create_action_defaults_status_to_confirmed(db, sample_user):
    from app.domains.tasks.actions import apply_task_action
    from app.domains.tasks.service import get_task

    result = await apply_task_action(
        db, sample_user.id, action="create", payload={"title": "Buy milk"}, record_audit=False
    )

    task = await get_task(db, sample_user.id, result["task_id"])
    assert task.status == "confirmed"
    assert task.completed_at is None


async def test_apply_create_action_with_scheduled_date_defaults_to_scheduled(db, sample_user):
    from datetime import date

    from app.domains.tasks.actions import apply_task_action
    from app.domains.tasks.service import get_task

    result = await apply_task_action(
        db,
        sample_user.id,
        action="create",
        payload={"title": "Timed task", "scheduled_date": "2026-05-03"},
        record_audit=False,
    )

    task = await get_task(db, sample_user.id, result["task_id"])
    assert task.status == "scheduled"
    assert task.scheduled_date == date(2026, 5, 3)


async def test_apply_create_action_done_stamps_completed_at(db, sample_user):
    from app.domains.tasks.actions import apply_task_action
    from app.domains.tasks.service import get_task

    result = await apply_task_action(
        db,
        sample_user.id,
        action="create",
        payload={"title": "Already done", "status": "done"},
        record_audit=False,
    )

    task = await get_task(db, sample_user.id, result["task_id"])
    assert task.status == "done"
    assert task.completed_at is not None


async def test_apply_create_action_requires_a_title(db, sample_user):
    from app.domains.tasks.actions import apply_task_action

    with pytest.raises(ValueError, match="title required"):
        await apply_task_action(db, sample_user.id, action="create", payload={}, record_audit=False)
