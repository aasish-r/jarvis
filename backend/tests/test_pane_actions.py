"""Seam 4: pane actions — generic capability invocation from a View Component.

A View Component action names an allowlisted Capability, the endpoint validates
params against its ``input_schema``, and the call runs through the same trust
spine as an assistant tool call. These tests drive the HTTP route against the
real test database and assert the observable effects (write + undo marker,
staged destructive, allowlist and param rejection).
"""

from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.ai.capabilities.views import get_view_component_spec
from app.core.auth.service import create_token
from app.domains.assistant_actions.models import AssistantAction, PendingAction
from app.domains.fitness.weight_models import WeightLog
from app.domains.goals import service as goals_service
from app.domains.guidelines import service as guidelines_service
from app.domains.mental.models import MentalFitnessLog
from app.domains.settings.service import get_or_create
from app.domains.sleep.models import SleepLog
from app.domains.tasks.models import Task


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _invoke(
    client,
    user_id: str,
    *,
    component_id: str = "tasks.list",
    action_id: str,
    params: dict | None = None,
):
    return await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(user_id),
        json={
            "component_id": component_id,
            "action_id": action_id,
            "params": params or {},
        },
    )


@pytest.mark.asyncio
async def test_allowlisted_write_applies_and_records_an_undoable_action(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Complete me", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client, sample_user.id, action_id="complete", params={"task_id": task.id}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "executed"
    assert body["message_id"]

    updated = await db.get(Task, task.id)
    assert updated.status == "done"

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "tasks.complete"
    assert action.undo_capability_name == "tasks.restore"
    assert action.status == "applied"
    # The action is linked to the appended message so the thread can show undo.
    assert action.message_id == body["message_id"]


@pytest.mark.asyncio
async def test_allowlisted_write_can_be_undone(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Undo me", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client, sample_user.id, action_id="complete", params={"task_id": task.id}
    )
    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )

    undo = await client.post(
        f"/api/conversation/actions/{action.id}/undo",
        headers=_headers(sample_user.id),
    )

    assert undo.status_code == 200
    assert (await db.get(Task, task.id)).status == "confirmed"
    await db.refresh(action)
    assert action.status == "undone"
    assert response.json()["message_id"]


@pytest.mark.asyncio
async def test_destructive_action_stages_a_pending_action(client, db, sample_user):
    settings = await get_or_create(db, sample_user.id)
    settings.allow_destructive_actions = True
    task = Task(user_id=sample_user.id, title="Delete me", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client, sample_user.id, action_id="delete", params={"task_id": task.id}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending"
    assert body["pending_action_id"]
    assert [view["component_id"] for view in body["views"]] == ["assistant.confirmation"]

    # Nothing executed yet.
    assert await db.get(Task, task.id) is not None
    pending = (
        (
            await db.execute(
                select(PendingAction).where(PendingAction.id == body["pending_action_id"])
            )
        )
        .scalars()
        .one()
    )
    assert pending.capability_name == "tasks.delete"


@pytest.mark.asyncio
async def test_destructive_action_is_blocked_when_not_allowed(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Keep me", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client, sample_user.id, action_id="delete", params={"task_id": task.id}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "blocked"
    assert await db.get(Task, task.id) is not None
    pending = (
        (await db.execute(select(PendingAction).where(PendingAction.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert pending == []


@pytest.mark.asyncio
async def test_non_allowlisted_action_is_rejected(client, db, sample_user):
    # `create` is a real Capability but not in tasks.list's allowlist.
    response = await _invoke(client, sample_user.id, action_id="create", params={"title": "Nope"})

    assert response.status_code == 404
    tasks = (await db.execute(select(Task).where(Task.user_id == sample_user.id))).scalars().all()
    assert tasks == []


@pytest.mark.asyncio
async def test_action_on_an_unknown_component_is_rejected(client, db, sample_user):
    response = await _invoke(
        client, sample_user.id, component_id="does.not.exist", action_id="complete"
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_invalid_params_are_rejected(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Missing id", status="confirmed")
    db.add(task)
    await db.flush()

    # `task_id` is required by tasks.complete.
    response = await _invoke(client, sample_user.id, action_id="complete", params={})

    assert response.status_code == 422
    assert (await db.get(Task, task.id)).status == "confirmed"


@pytest.mark.asyncio
async def test_unknown_params_are_rejected(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Extra params", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        action_id="complete",
        params={"task_id": task.id, "bogus": True},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_sleep_log_action_is_allowlisted_and_applies(client, db, sample_user):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="sleep.summary",
        action_id="log",
        params={"quality_score": 4, "bed_time": "23:00", "wake_time": "07:00"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "executed"
    assert [view["component_id"] for view in body["views"]] == ["sleep.summary"]

    logs = (
        (await db.execute(select(SleepLog).where(SleepLog.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert len(logs) == 1
    assert logs[0].quality_score == 4
    assert logs[0].status == "confirmed"


@pytest.mark.asyncio
async def test_mental_log_action_is_allowlisted_and_applies(client, db, sample_user):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="mental.mood",
        action_id="log",
        params={"session_type": "meditation", "mood_score": 7},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "executed"
    assert [view["component_id"] for view in body["views"]] == ["mental.mood"]

    logs = (
        (
            await db.execute(
                select(MentalFitnessLog).where(MentalFitnessLog.user_id == sample_user.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(logs) == 1
    assert logs[0].session_type == "meditation"
    assert logs[0].mood_score == 7


@pytest.mark.asyncio
async def test_non_allowlisted_action_on_sleep_view_is_rejected(client, db, sample_user):
    # `sleep.delete_log` exists, but only `log` is on sleep.summary's allowlist.
    response = await _invoke(
        client,
        sample_user.id,
        component_id="sleep.summary",
        action_id="delete",
        params={"log_id": "whatever"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_unknown_params_on_sleep_log_action_are_rejected(client, db, sample_user):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="sleep.summary",
        action_id="log",
        params={"quality_score": 4, "bogus": True},
    )

    assert response.status_code == 422
    logs = (
        (await db.execute(select(SleepLog).where(SleepLog.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert logs == []


@pytest.mark.asyncio
async def test_write_leaves_an_undo_marker_in_the_thread(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Threaded", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client, sample_user.id, action_id="complete", params={"task_id": task.id}
    )
    message_id = response.json()["message_id"]

    thread = await client.get("/api/conversation", headers=_headers(sample_user.id))
    assert thread.status_code == 200
    message = next(message for message in thread.json()["messages"] if message["id"] == message_id)
    assert message["actions"][0]["capability_name"] == "tasks.complete"
    assert message["actions"][0]["undoable"] is True


@pytest.mark.asyncio
async def test_goal_status_action_updates_and_records_an_undoable_action(client, db, sample_user):
    goal = await goals_service.create_goal(
        db, sample_user.id, {"name": "Ship the goals workspace", "category": "general"}
    )

    response = await _invoke(
        client,
        sample_user.id,
        component_id="goals.list",
        action_id="status",
        params={"goal_id": goal.id, "status": "inactive"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "executed"
    assert body["message_id"]

    await db.refresh(goal)
    assert goal.status == "inactive"

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "goals.update"
    assert action.undo_capability_name == "goals.update"
    assert action.status == "applied"


@pytest.mark.asyncio
async def test_guideline_toggle_action_updates_and_is_undoable(client, db, sample_user):
    guideline = await guidelines_service.create_guideline(
        db, sample_user.id, {"text": "No deep work after 6pm"}
    )
    assert guideline.is_hard is False

    response = await _invoke(
        client,
        sample_user.id,
        component_id="guidelines.list",
        action_id="toggle",
        params={"guideline_id": guideline.id, "is_hard": True},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "executed"

    await db.refresh(guideline)
    assert guideline.is_hard is True

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "guidelines.update"
    assert action.undo_capability_name == "guidelines.update"


@pytest.mark.asyncio
async def test_action_outside_a_component_allowlist_is_rejected(client, db, sample_user):
    # `goals.create` is a real Capability but not in goals.list's allowlist.
    response = await _invoke(
        client,
        sample_user.id,
        component_id="goals.list",
        action_id="create",
        params={"name": "Nope"},
    )

    assert response.status_code == 404
    goals = await goals_service.list_goals(db, sample_user.id)
    assert goals == []


@pytest.mark.asyncio
async def test_unknown_params_are_rejected_for_goals_actions(client, db, sample_user):
    goal = await goals_service.create_goal(
        db, sample_user.id, {"name": "Keep me", "category": "general"}
    )

    response = await _invoke(
        client,
        sample_user.id,
        component_id="goals.list",
        action_id="status",
        params={"goal_id": goal.id, "status": "inactive", "bogus": True},
    )

    assert response.status_code == 422
    await db.refresh(goal)
    assert goal.status == "active"


@pytest.mark.asyncio
async def test_allowlisted_weight_log_action_writes_through_the_trust_spine(
    client, db, sample_user
):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="fitness.weight_trend",
        action_id="log_weight",
        params={"weight_kg": 82.4},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "executed"
    assert body["message_id"]
    # Weight logging now records a hidden restore-style undo.
    assert [view["component_id"] for view in body["views"]] == ["fitness.weight_trend"]

    logs = (
        (await db.execute(select(WeightLog).where(WeightLog.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert [log.weight_kg for log in logs] == [82.4]

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "fitness.log_weight"
    assert action.undo_capability_name == "fitness.restore_weight"


@pytest.mark.asyncio
async def test_allowlisted_weight_log_action_can_be_undone(client, db, sample_user):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="fitness.weight_trend",
        action_id="log_weight",
        params={"weight_kg": 82.4},
    )
    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )

    undo = await client.post(
        f"/api/conversation/actions/{action.id}/undo",
        headers=_headers(sample_user.id),
    )

    assert undo.status_code == 200
    logs = (
        (await db.execute(select(WeightLog).where(WeightLog.user_id == sample_user.id)))
        .scalars()
        .all()
    )
    assert logs == []
    await db.refresh(action)
    assert action.status == "undone"
    assert response.json()["message_id"]


@pytest.mark.asyncio
async def test_unlisted_action_on_a_health_view_is_rejected(client, db, sample_user):
    # `delete` is a real Capability but not in fitness.weight_trend's allowlist.
    response = await _invoke(
        client,
        sample_user.id,
        component_id="fitness.weight_trend",
        action_id="delete",
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_health_action_unknown_params_are_rejected(client, db, sample_user):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="nutrition.log",
        action_id="log_meal",
        params={"description": "Chicken salad", "bogus": True},
    )

    assert response.status_code == 422


# --- Tasks Workspace allowlists (issue #53) --------------------------------


def test_tasks_views_declare_inline_write_allowlists():
    board = get_view_component_spec("tasks.board")
    assert board is not None
    assert board.actions["complete"].capability == "tasks.complete"
    assert board.actions["skip"].capability == "tasks.skip"
    assert board.actions["start"].capability == "tasks.start"
    assert board.actions["defer"].capability == "tasks.defer"
    assert board.actions["reschedule"].capability == "tasks.reschedule"
    assert board.actions["update"].capability == "tasks.update"
    assert board.actions["reorder"].capability == "tasks.reorder"

    task_list = get_view_component_spec("tasks.list")
    assert task_list is not None
    assert task_list.actions["complete"].capability == "tasks.complete"
    assert task_list.actions["skip"].capability == "tasks.skip"
    assert task_list.actions["defer"].capability == "tasks.defer"
    assert task_list.actions["delete"].capability == "tasks.delete"

    backlog = get_view_component_spec("tasks.backlog")
    assert backlog is not None
    assert backlog.actions["reschedule"].capability == "tasks.reschedule"

    today = get_view_component_spec("tasks.today")
    assert today is not None
    assert today.actions["reorder"].capability == "tasks.reorder"


@pytest.mark.asyncio
async def test_board_skip_action_is_allowlisted_and_applies(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Skip me", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        component_id="tasks.board",
        action_id="skip",
        params={"task_id": task.id},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "executed"
    assert (await db.get(Task, task.id)).status == "skipped"


@pytest.mark.asyncio
async def test_board_start_action_is_allowlisted_and_records_an_undoable_action(
    client, db, sample_user
):
    task = Task(user_id=sample_user.id, title="Start me", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        component_id="tasks.board",
        action_id="start",
        params={"task_id": task.id},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "executed"
    await db.refresh(task)
    assert task.status == "in_progress"

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "tasks.start"
    assert action.undo_capability_name == "tasks.restore"
    assert action.status == "applied"


@pytest.mark.asyncio
async def test_board_reorder_action_is_allowlisted_and_applies(client, db, sample_user):
    first = Task(
        user_id=sample_user.id, title="First", status="confirmed", priority=3, sort_rank=1024
    )
    second = Task(
        user_id=sample_user.id, title="Second", status="confirmed", priority=3, sort_rank=2048
    )
    db.add_all([first, second])
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        component_id="tasks.board",
        action_id="reorder",
        params={"task_id": first.id, "after_task_id": second.id},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "executed"

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "tasks.reorder"


@pytest.mark.asyncio
async def test_board_action_outside_its_allowlist_is_rejected(client, db, sample_user):
    # `create` is a real Capability but not in tasks.board's allowlist.
    response = await _invoke(
        client,
        sample_user.id,
        component_id="tasks.board",
        action_id="create",
        params={"title": "Nope"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_board_action_unknown_params_are_rejected(client, db, sample_user):
    task = Task(user_id=sample_user.id, title="Keep me", status="confirmed")
    db.add(task)
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        component_id="tasks.board",
        action_id="complete",
        params={"task_id": task.id, "bogus": True},
    )

    assert response.status_code == 422
    assert (await db.get(Task, task.id)).status == "confirmed"


# --- Planner Workspace allowlists (issue #54) ------------------------------


def test_planner_views_declare_their_allowlists():
    session = get_view_component_spec("planner.sessionResolution")
    assert session is not None
    assert session.actions["resolve"].capability == "planner.resolve_session"

    # The day-plan Pane now routes its decisions and slot writes through the
    # trust spine instead of Workspace-owned REST calls.
    day_plan = get_view_component_spec("planner.dayPlan")
    assert day_plan is not None
    assert day_plan.actions["accept"].capability == "planner.accept_block"
    assert day_plan.actions["reject"].capability == "planner.reject_block"
    assert day_plan.actions["create_slot"].capability == "planner.create_slot"
    assert day_plan.actions["update_slot"].capability == "planner.update_slot"
    assert day_plan.actions["delete_slot"].capability == "planner.delete_slot"


@pytest.mark.asyncio
async def test_planner_accept_action_creates_a_slot_and_records_an_undoable_action(
    client, db, sample_user
):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="planner.dayPlan",
        action_id="accept",
        params={
            "date": "2026-09-20",
            "block_index": 0,
            "block_type": "focus",
            "starts_at": "2026-09-20T09:00:00",
            "ends_at": "2026-09-20T10:00:00",
            "life_area": "work",
            "effort_category": "deep_work",
            "task_ids": [],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "executed"
    assert body["message_id"]

    from app.domains.planner.service import list_slots_for_day

    slots = await list_slots_for_day(db, sample_user.id, date(2026, 9, 20))
    assert len(slots) == 1
    assert slots[0].source == "ai"

    action = (
        (await db.execute(select(AssistantAction).where(AssistantAction.user_id == sample_user.id)))
        .scalars()
        .one()
    )
    assert action.capability_name == "planner.accept_block"
    assert action.undo_capability_name == "planner.delete_slot"


@pytest.mark.asyncio
async def test_planner_reject_action_records_feedback_without_a_slot(client, db, sample_user):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="planner.dayPlan",
        action_id="reject",
        params={"date": "2026-09-20", "block_index": 1, "reason": "Not today"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "executed"

    from app.domains.planner.service import list_slots_for_day

    assert await list_slots_for_day(db, sample_user.id, date(2026, 9, 20)) == []

    from app.domains.audit.models import AiAuditLog

    logs = (
        (
            await db.execute(
                select(AiAuditLog).where(
                    AiAuditLog.user_id == sample_user.id,
                    AiAuditLog.action_type == "day_plan_feedback",
                )
            )
        )
        .scalars()
        .all()
    )
    assert logs[0].output_data["action"] == "reject"


@pytest.mark.asyncio
async def test_planner_delete_slot_action_is_destructive_and_stages(client, db, sample_user):
    from app.domains.planner.models import TimeBlock

    settings = await get_or_create(db, sample_user.id)
    settings.allow_destructive_actions = True
    block = TimeBlock(
        id="slot-1",
        user_id=sample_user.id,
        title="Cancel me",
        block_type="focus",
        life_area="work",
        source="manual",
        starts_at=datetime(2026, 9, 20, 9, 0),
        ends_at=datetime(2026, 9, 20, 10, 0),
        status="planned",
    )
    db.add(block)
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        component_id="planner.dayPlan",
        action_id="delete_slot",
        params={"block_id": block.id},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending"
    assert [view["component_id"] for view in body["views"]] == ["assistant.confirmation"]
    # Nothing cancelled yet.
    assert (await db.get(TimeBlock, block.id)).status == "planned"

    pending = (
        (
            await db.execute(
                select(PendingAction).where(PendingAction.id == body["pending_action_id"])
            )
        )
        .scalars()
        .one()
    )
    assert pending.capability_name == "planner.delete_slot"


@pytest.mark.asyncio
async def test_planner_action_unknown_params_are_rejected(client, db, sample_user):
    response = await _invoke(
        client,
        sample_user.id,
        component_id="planner.dayPlan",
        action_id="reject",
        params={"date": "2026-09-20", "block_index": 0, "bogus": True},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_planner_action_invalid_params_are_rejected(client, db, sample_user):
    # `block_index` is required by planner.reject_block.
    response = await _invoke(
        client,
        sample_user.id,
        component_id="planner.dayPlan",
        action_id="reject",
        params={"date": "2026-09-20"},
    )

    assert response.status_code == 422
