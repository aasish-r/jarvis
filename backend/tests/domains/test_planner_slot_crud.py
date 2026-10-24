"""End-to-end tests for the planner slot CRUD (Phase 9 Plan 01 Task 2).

Tests slot lifecycle: create, update (time + tasks), cancel, 404 guards, and
user isolation. Verifies task-date mirroring (D-14/D-15/D-16).
"""

import pytest

from app.domains.planner.models import TimeBlock

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "planner@example.com",
            "password": _TEST_PASSWORD,
            "name": "Planner User",
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
async def task_id(client, auth_and_user):
    """Create a task and return its id."""
    headers, _ = auth_and_user
    res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Sample task", "priority": 2},
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


# ---- Basic slot creation ----


async def test_create_slot_basic(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["block_type"] == "focus"
    assert body["source"] == "manual"
    assert body["status"] == "planned"
    assert body["title"] == "Focus Block"
    assert body["life_area"] == "personal"
    assert body["tasks"] == []
    assert "id" in body


async def test_create_slot_persists_custom_title(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "title": "Morning focus",
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["title"] == "Morning focus"


async def test_create_task_slot_with_mixed_task_life_areas_requires_explicit_life_area(
    client, auth_and_user
):
    headers, _ = auth_and_user
    work_goal = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Work goal", "category": "career", "life_area": "work"},
    )
    assert work_goal.status_code == 200, work_goal.text
    personal_goal = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Home goal", "category": "home", "life_area": "personal"},
    )
    assert personal_goal.status_code == 200, personal_goal.text

    work_task = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Work task", "goal_id": work_goal.json()["id"]},
    )
    personal_task = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Personal task", "goal_id": personal_goal.json()["id"]},
    )
    assert work_task.status_code == 200, work_task.text
    assert personal_task.status_code == 200, personal_task.text

    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-05-27T14:00:00",
            "ends_at": "2026-05-27T15:00:00",
            "task_ids": [work_task.json()["id"], personal_task.json()["id"]],
        },
    )
    assert res.status_code == 400


# ---- Slot with task_ids + date mirror ----


async def test_create_slot_with_tasks_mirrors_date(client, auth_and_user, task_id):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-05-27T14:00:00",
            "ends_at": "2026-05-27T15:00:00",
            "task_ids": [task_id],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["tasks"]) == 1
    assert body["tasks"][0]["id"] == task_id

    # Verify task's scheduled_date was mirrored.
    task_res = await client.get(f"/api/tasks/{task_id}", headers=headers)
    assert task_res.status_code == 200, task_res.text
    assert task_res.json()["scheduled_date"] == "2026-05-27"


async def test_create_task_slot_derives_title_from_shared_goal(client, auth_and_user):
    headers, _ = auth_and_user
    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Launch Jarvis", "category": "work"},
    )
    assert goal_res.status_code == 200, goal_res.text
    goal_id = goal_res.json()["id"]

    first_task = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Write launch notes", "priority": 2, "goal_id": goal_id},
    )
    assert first_task.status_code == 200, first_task.text
    second_task = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Review launch checklist", "priority": 2, "goal_id": goal_id},
    )
    assert second_task.status_code == 200, second_task.text

    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-05-27T14:00:00",
            "ends_at": "2026-05-27T15:00:00",
            "task_ids": [first_task.json()["id"], second_task.json()["id"]],
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["title"] == "Launch Jarvis"


# ---- Update slot time mirrors new date to linked tasks ----


async def test_update_slot_time_mirrors_date(client, auth_and_user, task_id):
    headers, _ = auth_and_user
    # Create slot on May 27.
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-05-27T14:00:00",
            "ends_at": "2026-05-27T15:00:00",
            "task_ids": [task_id],
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    # Move slot to May 28.
    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"starts_at": "2026-05-28T10:00:00", "ends_at": "2026-05-28T11:00:00"},
    )
    assert patch_res.status_code == 200, patch_res.text

    # Task's scheduled_date should now be May 28.
    task_res = await client.get(f"/api/tasks/{task_id}", headers=headers)
    assert task_res.status_code == 200, task_res.text
    assert task_res.json()["scheduled_date"] == "2026-05-28"


async def test_update_slot_title(client, auth_and_user):
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "title": "Morning focus",
            "block_type": "focus",
            "starts_at": "2026-05-27T09:00:00",
            "ends_at": "2026-05-27T10:00:00",
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"title": "Planner polish"},
    )
    assert patch_res.status_code == 200, patch_res.text
    assert patch_res.json()["title"] == "Planner polish"


# ---- Update slot task_ids (remove one, add another) ----


async def test_update_slot_task_ids(client, auth_and_user, task_id):
    headers, _ = auth_and_user
    # Create a second task.
    res2 = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Task B", "priority": 3},
    )
    assert res2.status_code == 200, res2.text
    task_b_id = res2.json()["id"]

    # Create slot with first task.
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-05-27T09:00:00",
            "ends_at": "2026-05-27T10:00:00",
            "task_ids": [task_id],
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    # PATCH to replace with second task only.
    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"task_ids": [task_b_id]},
    )
    assert patch_res.status_code == 200, patch_res.text
    body = patch_res.json()
    assert len(body["tasks"]) == 1
    assert body["tasks"][0]["id"] == task_b_id


# ---- Cancel slot (soft) ----


async def test_cancel_slot_soft(client, auth_and_user, task_id):
    headers, _ = auth_and_user
    # Create slot with task.
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-05-27T14:00:00",
            "ends_at": "2026-05-27T15:00:00",
            "task_ids": [task_id],
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    # Cancel the slot.
    del_res = await client.delete(f"/api/planner/slots/{slot_id}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json() == {"ok": True}

    # Task's scheduled_date should be unchanged (D-16).
    task_res = await client.get(f"/api/tasks/{task_id}", headers=headers)
    assert task_res.status_code == 200, task_res.text
    assert task_res.json()["scheduled_date"] == "2026-05-27"


# ---- 404 on missing slot ----


async def test_patch_nonexistent_slot_returns_404(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.patch(
        "/api/planner/slots/nonexistent-id",
        headers=headers,
        json={"notes": "updated"},
    )
    assert res.status_code == 404


async def test_delete_nonexistent_slot_returns_404(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.delete("/api/planner/slots/nonexistent-id", headers=headers)
    assert res.status_code == 404


# ---- User isolation ----


async def test_user_isolation(client, auth_and_user):
    headers_a, _ = auth_and_user

    # User A creates a slot.
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers_a,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    # Register user B.
    res_b = await client.post(
        "/api/auth/register",
        json={
            "email": "planner_b@example.com",
            "password": _TEST_PASSWORD,
            "name": "B",
        },
    )
    assert res_b.status_code == 200, res_b.text
    headers_b = {"Authorization": f"Bearer {res_b.json()['token']}"}

    # User B cannot PATCH user A's slot.
    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers_b,
        json={"notes": "hacked"},
    )
    assert patch_res.status_code == 404

    # User B cannot DELETE user A's slot.
    del_res = await client.delete(f"/api/planner/slots/{slot_id}", headers=headers_b)
    assert del_res.status_code == 404


# ---- Goal linking ----


@pytest.fixture
async def goal_id(client, auth_and_user):
    """Create a goal and return its id."""
    headers, _ = auth_and_user
    res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Fitness", "category": "health", "life_area": "personal"},
    )
    assert res.status_code == 200, res.text
    return res.json()["id"]


async def test_create_slot_with_explicit_goal(client, auth_and_user, goal_id):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
            "goal_id": goal_id,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["goal"]["id"] == goal_id
    assert body["goal"]["name"] == "Fitness"
    assert body["title"] == "Fitness"  # title derived from goal


async def test_create_slot_auto_derives_goal_from_single_task(client, auth_and_user, goal_id):
    headers, _ = auth_and_user
    # Create a task linked to the goal
    task_res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Morning run", "goal_id": goal_id},
    )
    assert task_res.status_code == 200, task_res.text
    task_id = task_res.json()["id"]

    # Create slot with that task, no explicit goal
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-07-03T07:00:00",
            "ends_at": "2026-07-03T08:00:00",
            "task_ids": [task_id],
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["goal"]["id"] == goal_id
    assert body["title"] == "Fitness"


async def test_create_slot_no_goal_when_tasks_have_conflicting_goals(client, auth_and_user):
    headers, _ = auth_and_user
    goal_a = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Goal A", "category": "work", "life_area": "work"},
    )
    goal_b = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Goal B", "category": "home", "life_area": "personal"},
    )
    task_a = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Task A", "goal_id": goal_a.json()["id"]},
    )
    task_b = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Task B", "goal_id": goal_b.json()["id"]},
    )

    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-07-03T14:00:00",
            "ends_at": "2026-07-03T15:00:00",
            "task_ids": [task_a.json()["id"], task_b.json()["id"]],
            "life_area": "work",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["goal"] is None


async def test_update_slot_set_goal(client, auth_and_user):
    headers, _ = auth_and_user
    # Create slot without goal
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
        },
    )
    assert create_res.status_code == 200
    slot_id = create_res.json()["id"]
    assert create_res.json()["goal"] is None

    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Reading", "category": "personal", "life_area": "personal"},
    )
    assert goal_res.status_code == 200

    # Update to set goal
    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"goal_id": goal_res.json()["id"]},
    )
    assert patch_res.status_code == 200
    body = patch_res.json()
    assert body["goal"]["id"] == goal_res.json()["id"]
    assert body["title"] == "Reading"


async def test_update_slot_clear_goal(client, auth_and_user, goal_id):
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
            "goal_id": goal_id,
        },
    )
    assert create_res.status_code == 200
    slot_id = create_res.json()["id"]

    # Clear goal
    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"goal_id": None},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["goal"] is None


async def test_update_slot_nonexistent_goal_returns_400(client, auth_and_user):
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
        },
    )
    assert create_res.status_code == 200
    slot_id = create_res.json()["id"]

    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"goal_id": "nonexistent-goal-id"},
    )
    assert patch_res.status_code == 400


async def test_create_slot_with_goal_derives_life_area(client, auth_and_user):
    headers, _ = auth_and_user
    goal_res = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Career Growth", "category": "career", "life_area": "work"},
    )
    assert goal_res.status_code == 200

    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-07-03T09:00:00",
            "ends_at": "2026-07-03T10:00:00",
            "goal_id": goal_res.json()["id"],
        },
    )
    assert res.status_code == 200
    assert res.json()["life_area"] == "work"


# ---- Durability: writes must commit before the response ----


async def test_create_slot_is_durable_before_response(client, auth_and_user, db):
    """A created slot must survive get_db's teardown even if it rolls back.

    In tests the client shares the `db` session and never commits, so a
    route that only flushes looks identical to one that commits. Rolling back
    explicitly reproduces production teardown; the row must still be there.
    """
    from sqlalchemy import select

    from app.domains.planner.models import TimeBlock
    from tests.conftest import test_session

    headers, _ = auth_and_user
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "title": "Durable slot",
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert res.status_code == 200, res.text
    slot_id = res.json()["id"]

    await db.rollback()

    async with test_session() as fresh:
        row = (
            await fresh.execute(select(TimeBlock).where(TimeBlock.id == slot_id))
        ).scalar_one_or_none()
    assert row is not None
    assert row.title == "Durable slot"


async def test_update_slot_is_durable_before_response(client, auth_and_user, db):
    from sqlalchemy import select

    from app.domains.planner.models import TimeBlock
    from tests.conftest import test_session

    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    patch_res = await client.patch(
        f"/api/planner/slots/{slot_id}",
        headers=headers,
        json={"title": "Renamed and durable"},
    )
    assert patch_res.status_code == 200, patch_res.text

    await db.rollback()

    async with test_session() as fresh:
        row = (
            await fresh.execute(select(TimeBlock).where(TimeBlock.id == slot_id))
        ).scalar_one_or_none()
    assert row is not None
    assert row.title == "Renamed and durable"


# ---- Declared effects ----


async def test_create_slot_declares_day_plan_effect(client, auth_and_user):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert res.status_code == 200, res.text
    assert res.headers.get("x-data-effects") == "dayPlan:2026-05-26"


async def test_create_slot_with_task_declares_task_effect(client, auth_and_user, task_id):
    headers, _ = auth_and_user
    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
            "task_ids": [task_id],
        },
    )
    assert res.status_code == 200, res.text
    effects = res.headers.get("x-data-effects", "")
    assert "dayPlan:2026-05-26" in effects
    assert "tasks" in effects.split(",")


async def test_delete_slot_declares_day_plan_effect(client, auth_and_user):
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    del_res = await client.delete(f"/api/planner/slots/{slot_id}", headers=headers)
    assert del_res.status_code == 200, del_res.text
    assert del_res.headers.get("x-data-effects") == "dayPlan:2026-05-26"


async def test_complete_slot_declares_day_plan_and_momentum(client, auth_and_user):
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    done_res = await client.post(f"/api/planner/slots/{slot_id}/complete", headers=headers)
    assert done_res.status_code == 200, done_res.text
    effects = done_res.headers.get("x-data-effects", "").split(",")
    assert "dayPlan:2026-05-26" in effects
    assert "momentum:2026-05-26" in effects


async def test_cancel_route_stores_the_reason(client, auth_and_user, db):
    """The web's cancel popover writes the reason onto the block itself (#223)."""
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    res = await client.post(
        f"/api/planner/slots/{slot_id}/cancel",
        headers=headers,
        json={"reason": "capacity"},
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "cancelled"
    assert body["cancellation_reason"] == "capacity"
    block = await db.get(TimeBlock, slot_id)
    await db.refresh(block)
    assert block.status == "cancelled"
    assert block.cancellation_reason == "capacity"


async def test_cancel_route_with_a_series_scope_ends_the_series(client, auth_and_user, db):
    """``scope=all`` cancels this occurrence and deletes the series in one write."""
    from app.domains.planner.models import SlotSeries

    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "title": "Morning writing",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
            "recurrence": {"freq": "weekly", "weekdays": [1, 2, 3, 4, 5]},
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    res = await client.post(
        f"/api/planner/slots/{slot_id}/cancel",
        headers=headers,
        json={"reason": "no-longer-matters", "scope": "all"},
    )

    assert res.status_code == 200, res.text
    block = await db.get(TimeBlock, slot_id)
    await db.refresh(block)
    assert block.status == "cancelled"
    assert block.cancellation_reason == "no-longer-matters"
    series = await db.execute(
        SlotSeries.__table__.select().where(SlotSeries.user_id == block.user_id)
    )
    assert series.first() is None
