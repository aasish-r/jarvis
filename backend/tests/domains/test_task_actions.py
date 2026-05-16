import sys
import types

import pytest


# Register a lightweight TaskComment model + stub `app.domains.comments` modules at import
# time, BEFORE the autouse setup_db fixture builds the schema. Comments is being built in a
# parallel branch and is not present here yet.
# TODO(phase1-merge): delete this stub once `app.domains.comments` lands.
# `sys.modules.setdefault` is no-op if already set, so once Phase 1 merges
# and pytest collection imports the real comments package first, this stub
# becomes inert. If pytest happens to import this test file first, the stub
# wins for the whole test run — at that point we want a hard error so we
# remember to remove this scaffolding.
def _install_comments_stub():
    from sqlalchemy import Column, ForeignKey, Integer, String

    from app.core.models import Base

    class TaskComment(Base):
        __tablename__ = "task_comments_stub_for_tests"
        id = Column(Integer, primary_key=True, autoincrement=True)
        user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
        task_id = Column(String(36), ForeignKey("tasks.id"), nullable=False)
        body = Column(String, nullable=True)
        source = Column(String(50), nullable=True)

    models_mod = types.ModuleType("app.domains.comments.models")
    models_mod.TaskComment = TaskComment

    async def create_comment(
        db,
        user_id,
        task_id,
        *,
        body=None,
        source="telegram_ai",
        attachment_ids=None,
        source_message_id=None,
        ai_confidence=None,
    ):
        c = TaskComment(user_id=user_id, task_id=task_id, body=body, source=source)
        db.add(c)
        await db.flush()
        return c

    service_mod = types.ModuleType("app.domains.comments.service")
    service_mod.create_comment = create_comment

    pkg_mod = types.ModuleType("app.domains.comments")

    sys.modules.setdefault("app.domains.comments", pkg_mod)
    sys.modules.setdefault("app.domains.comments.models", models_mod)
    sys.modules.setdefault("app.domains.comments.service", service_mod)


_install_comments_stub()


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
        payload={"body": "budget is 10k", "source": "telegram_ai", "attachment_ids": []},
    )
    from app.domains.comments.models import TaskComment
    from sqlalchemy import select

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
