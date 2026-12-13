"""Ambient View Component actions (#220): no Conversation message, action_id.

An **ambient** action still records the trust action and its undo, but never
appends the assistant marker message a non-ambient write leaves in the thread.
These tests drive ``/actions/invoke`` and the registry metadata: the board's
gestures must not spam the Conversation, while every other view keeps today's
behaviour. The invoke route also maps a Capability's ``LookupError`` to 404 and
its ``ValueError`` to 422 instead of leaking a 500.
"""

from datetime import date, timedelta

from sqlalchemy import select

from app.ai.capabilities.views import get_view_component_spec
from app.core.auth.service import create_token
from app.core.models import User
from app.core.time import today as today_helper
from app.domains.assistant_actions.models import AssistantAction
from app.domains.conversation.models import Message
from app.domains.tasks.models import Task

DAY = date(2026, 10, 23)


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _invoke(
    client,
    user_id: str,
    *,
    component_id: str = "tasks.whiteboard",
    action_id: str,
    params: dict | None = None,
):
    return await client.post(
        "/api/conversation/actions/invoke",
        headers=_headers(user_id),
        json={"component_id": component_id, "action_id": action_id, "params": params or {}},
    )


async def _task(db, user_id: str, title: str = "Card", **fields) -> Task:
    defaults = {"status": "confirmed"}
    defaults.update(fields)
    task = Task(user_id=user_id, title=title, **defaults)
    db.add(task)
    await db.flush()
    return task


async def _actions(db) -> list[AssistantAction]:
    return list((await db.execute(select(AssistantAction))).scalars().all())


async def _messages(db) -> list[Message]:
    return list((await db.execute(select(Message))).scalars().all())


def test_whiteboard_actions_declare_the_expected_ambient_flags():
    spec = get_view_component_spec("tasks.whiteboard")
    assert spec is not None
    assert {action_id: action.capability for action_id, action in spec.actions.items()} == {
        "complete": "tasks.complete",
        "capture": "tasks.create",
        "board_update": "tasks.board_update",
    }
    assert spec.actions["complete"].ambient is True
    assert spec.actions["capture"].ambient is True
    assert spec.actions["board_update"].ambient is True

    # Every other view keeps the non-ambient behaviour: this is additive.
    tasks_list = get_view_component_spec("tasks.list")
    assert tasks_list is not None
    assert all(not action.ambient for action in tasks_list.actions.values())


async def test_ambient_board_update_returns_action_id_without_a_message(client, db, sample_user):
    # Seed an unplaced card so the place-today gesture always schedules it for
    # the real user-local today on any run date (a card already in today would
    # be rank-only and keep its date).
    task = await _task(db, sample_user.id)

    response = await _invoke(
        client,
        sample_user.id,
        action_id="board_update",
        params={"task_id": task.id, "gesture": "place", "zone": "today"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "executed"
    assert body["action_id"]
    assert body["message_id"] is None
    assert "tasks" in response.headers.get("x-data-effects", "").split(",")

    await db.refresh(task)
    assert task.status == "scheduled"
    assert task.scheduled_date == await today_helper(db, sample_user.id)
    assert task.board_rank is not None

    actions = await _actions(db)
    assert len(actions) == 1
    action = actions[0]
    assert action.id == body["action_id"]
    assert action.message_id is None
    assert action.capability_name == "tasks.board_update"
    assert action.undo_capability_name == "tasks.restore"
    assert action.undo_params is not None
    assert action.undo_params["task_id"] == task.id
    assert action.status == "applied"

    assert await _messages(db) == []


async def test_ambient_complete_crosses_off_without_a_message(client, db, sample_user):
    task = await _task(db, sample_user.id)

    response = await _invoke(
        client, sample_user.id, action_id="complete", params={"task_id": task.id}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action_id"]
    assert body["message_id"] is None
    await db.refresh(task)
    assert task.status == "done"
    assert await _messages(db) == []


async def test_ambient_capture_creates_a_card_without_a_message(client, db, sample_user):
    response = await _invoke(
        client, sample_user.id, action_id="capture", params={"title": "Call the plumber"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action_id"]
    assert body["message_id"] is None
    tasks = list((await db.execute(select(Task))).scalars().all())
    assert [task.title for task in tasks] == ["Call the plumber"]
    assert await _messages(db) == []


async def test_non_ambient_action_still_appends_its_marker_message(client, db, sample_user):
    task = await _task(db, sample_user.id)

    response = await _invoke(
        client,
        sample_user.id,
        component_id="tasks.list",
        action_id="complete",
        params={"task_id": task.id},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action_id"]
    assert body["message_id"]

    messages = sorted(await _messages(db), key=lambda m: m.created_at)
    # The tap is the owner's act (hidden from the thread, #577), then the marker.
    assert [m.role for m in messages] == ["owner_act", "assistant"]
    assert messages[1].id == body["message_id"]
    actions = await _actions(db)
    assert actions[0].id == body["action_id"]
    assert actions[0].message_id == body["message_id"]


async def test_board_update_unknown_task_is_404_and_writes_nothing(client, db, sample_user):
    response = await _invoke(
        client,
        sample_user.id,
        action_id="board_update",
        params={"task_id": "does-not-exist", "gesture": "place", "zone": "today"},
    )

    assert response.status_code == 404
    assert await _actions(db) == []
    assert await _messages(db) == []


async def test_board_update_foreign_task_is_404(client, db, sample_user):
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    foreign = Task(user_id=other.id, title="Not yours", status="confirmed")
    db.add(foreign)
    await db.flush()

    response = await _invoke(
        client,
        sample_user.id,
        action_id="board_update",
        params={"task_id": foreign.id, "gesture": "place", "zone": "today"},
    )

    assert response.status_code == 404
    await db.refresh(foreign)
    assert foreign.scheduled_date is None
    assert await _actions(db) == []


async def test_invalid_board_gesture_is_422_without_a_partial_write(client, db, sample_user):
    task = await _task(db, sample_user.id)

    invalid = [
        {"task_id": task.id, "gesture": "place"},
        {"task_id": task.id, "gesture": "place", "zone": "today", "color": "sage"},
        {"task_id": task.id, "gesture": "color"},
        {"task_id": task.id, "gesture": "restore", "after_task_id": "other"},
    ]
    for params in invalid:
        response = await _invoke(client, sample_user.id, action_id="board_update", params=params)
        assert response.status_code == 422, (params, response.text)

    await db.refresh(task)
    assert task.status == "confirmed"
    assert task.scheduled_date is None
    assert await _actions(db) == []
    assert await _messages(db) == []


async def test_cross_zone_neighbour_is_422_without_a_partial_write(client, db, sample_user):
    # Anchor to the user's real today: the board's zones are relative to it, so a
    # fixed date would drift out of the week window and stop being cross-zone.
    day = await today_helper(db, sample_user.id)
    neighbour = await _task(
        db, sample_user.id, status="scheduled", scheduled_date=day + timedelta(days=2)
    )
    moving = await _task(db, sample_user.id)

    response = await _invoke(
        client,
        sample_user.id,
        action_id="board_update",
        params={
            "task_id": moving.id,
            "gesture": "place",
            "zone": "today",
            "after_task_id": neighbour.id,
        },
    )

    assert response.status_code == 422
    await db.refresh(moving)
    assert moving.scheduled_date is None
    assert await _actions(db) == []


async def test_ambient_action_can_be_undone_by_its_action_id(client, db, sample_user):
    task = await _task(db, sample_user.id, status="scheduled", scheduled_date=DAY)
    response = await _invoke(
        client,
        sample_user.id,
        action_id="board_update",
        params={"task_id": task.id, "gesture": "place", "zone": "someday"},
    )
    action_id = response.json()["action_id"]

    undo = await client.post(
        f"/api/conversation/actions/{action_id}/undo", headers=_headers(sample_user.id)
    )

    assert undo.status_code == 200, undo.text
    body = undo.json()
    assert body["status"] == "undone"
    # The write and its undo are both silent: an ambient gesture leaves no
    # assistant markers in the Conversation at any point in its lifecycle.
    assert body["message_id"] is None
    assert await _messages(db) == []
    await db.refresh(task)
    assert task.status == "scheduled"
    assert task.scheduled_date == DAY
    action = (await db.execute(select(AssistantAction))).scalars().one()
    assert action.status == "undone"
