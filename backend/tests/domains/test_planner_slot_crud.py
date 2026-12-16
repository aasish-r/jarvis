"""End-to-end tests for the planner slot CRUD (Phase 9 Plan 01 Task 2).

Tests slot lifecycle: create, update (time + tasks), cancel, 404 guards, and
user isolation. Verifies task-date mirroring (D-14/D-15/D-16).
"""

from datetime import datetime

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


async def test_create_slot_keeps_the_instant_of_a_time_with_an_offset(client, auth_and_user):
    """15:00+05:30 and 09:30Z are the same instant; the column keeps no offset,
    so an offset time must be stored as UTC rather than as its wall clock
    (staging 2026-12-16 stored 15:00+05:30 as 15:00 UTC)."""
    headers, _ = auth_and_user
    with_offset = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T15:00:00+05:30",
            "ends_at": "2026-05-26T15:30:00+05:30",
        },
    )
    in_utc = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:30:00Z",
            "ends_at": "2026-05-26T10:00:00Z",
        },
    )
    assert with_offset.status_code == 200, with_offset.text
    assert in_utc.status_code == 200, in_utc.text
    first, second = with_offset.json(), in_utc.json()
    assert datetime.fromisoformat(first["starts_at"]) == datetime.fromisoformat(second["starts_at"])
    assert datetime.fromisoformat(first["ends_at"]) == datetime.fromisoformat(second["ends_at"])


async def test_create_slot_rejects_a_retired_block_type(client, auth_and_user):
    """ADR-0050: the API accepts only the two surviving slot kinds."""
    headers, _ = auth_and_user
    for block_type in ("task", "break", "personal"):
        res = await client.post(
            "/api/planner/slots",
            headers=headers,
            json={
                "block_type": block_type,
                "starts_at": "2026-05-26T09:00:00",
                "ends_at": "2026-05-26T10:00:00",
            },
        )
        assert res.status_code == 422, (block_type, res.text)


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
            "block_type": "focus",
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
            "block_type": "focus",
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
            "block_type": "focus",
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
            "block_type": "focus",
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
            "block_type": "focus",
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


# ---- Delete slot ----


async def test_delete_slot_leaves_linked_tasks_scheduled(client, auth_and_user, task_id):
    headers, _ = auth_and_user
    # Create slot with task.
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-27T14:00:00",
            "ends_at": "2026-05-27T15:00:00",
            "task_ids": [task_id],
        },
    )
    assert create_res.status_code == 200, create_res.text
    slot_id = create_res.json()["id"]

    # Delete the slot.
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
            "block_type": "focus",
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
            "block_type": "focus",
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
            "block_type": "focus",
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
    # A deleted slot leaves every surface that counts it: the day, momentum,
    # the coach's day loop and the Focus page (ADR-0064).
    assert set(del_res.headers.get("x-data-effects", "").split(",")) == {
        "dayPlan:2026-05-26",
        "momentum:2026-05-26",
        "coaching",
        "mental",
    }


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


# ---- Recurring occurrence task content (#235) ----


@pytest.fixture
def mock_gcal_empty(monkeypatch):
    """Keep the day reads off the Google Calendar client."""

    async def _mock(db, user_id, d):
        return []

    monkeypatch.setattr("app.domains.planner.compute_day.gcal_list_events", _mock)


async def test_update_series_occurrence_task_ids_keeps_the_series(
    client, auth_and_user, mock_gcal_empty
):
    """A task-only write on one occurrence is content, not a series edit."""
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "title": "Morning writing",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
            "recurrence": {"freq": "daily", "interval": 1},
        },
    )
    assert create_res.status_code == 200, create_res.text
    occurrence = create_res.json()
    series_id = occurrence["series_id"]
    assert series_id is not None

    task_res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Write intro", "priority": 2},
    )
    assert task_res.status_code == 200, task_res.text
    task_id = task_res.json()["id"]

    # The task is on the day's unscheduled rail before it is attached.
    before = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert before.status_code == 200, before.text
    assert task_id in [task["id"] for task in before.json()["unscheduled_tasks"]]

    patch_res = await client.patch(
        f"/api/planner/slots/{occurrence['id']}",
        headers=headers,
        json={"title": "Morning writing", "task_ids": [task_id]},
    )
    assert patch_res.status_code == 200, patch_res.text
    body = patch_res.json()
    assert body["series_id"] == series_id
    assert [task["id"] for task in body["tasks"]] == [task_id]
    assert body["title"] == "Morning writing"
    assert body["recurrence"]["freq"] == "daily"
    assert body["recurrence"]["interval"] == 1

    # The sibling occurrence is created empty: the series stays content-free.
    next_day = await client.get("/api/planner/day?date=2026-05-27", headers=headers)
    assert next_day.status_code == 200, next_day.text
    siblings = [
        block for block in next_day.json()["scheduled_blocks"] if block["series_id"] == series_id
    ]
    assert len(siblings) == 1
    assert siblings[0]["id"] != occurrence["id"]
    assert siblings[0]["tasks"] == []

    # The attached task is on the grid, so the day's rail no longer offers it.
    same_day = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert same_day.status_code == 200, same_day.text
    assert task_id not in [task["id"] for task in same_day.json()["unscheduled_tasks"]]


async def test_create_recurring_slot_with_tasks_is_rejected(client, auth_and_user):
    """A brand-new repeat cannot take resources; the copy points at an occurrence."""
    headers, _ = auth_and_user
    task_res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Write intro", "priority": 2},
    )
    assert task_res.status_code == 200, task_res.text

    res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "title": "Morning writing",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
            "task_ids": [task_res.json()["id"]],
            "recurrence": {"freq": "daily"},
        },
    )

    assert res.status_code == 400, res.text
    detail = res.json()["detail"]
    assert "can't link tasks" in detail
    assert "single occurrence" in detail


async def test_scope_all_occurrence_edit_applies_task_ids_to_the_occurrence(client, auth_and_user):
    """A scoped series edit keeps occurrence task content instead of dropping it."""
    headers, _ = auth_and_user
    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "title": "Morning writing",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
            "recurrence": {"freq": "daily", "interval": 1},
        },
    )
    assert create_res.status_code == 200, create_res.text
    occurrence = create_res.json()

    task_res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Write intro", "priority": 2},
    )
    assert task_res.status_code == 200, task_res.text
    task_id = task_res.json()["id"]

    patch_res = await client.patch(
        f"/api/planner/slots/{occurrence['id']}",
        headers=headers,
        json={
            "title": "Renamed series",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
            "recurrence": {"freq": "daily", "interval": 1},
            "scope": "all",
            "task_ids": [task_id],
        },
    )
    assert patch_res.status_code == 200, patch_res.text
    body = patch_res.json()
    assert body["series_id"] == occurrence["series_id"]
    assert body["title"] == "Renamed series"
    assert [task["id"] for task in body["tasks"]] == [task_id]

    # The occurrence's content is not a series default: the sibling stays empty.
    next_day = await client.get("/api/planner/day?date=2026-05-27", headers=headers)
    assert next_day.status_code == 200, next_day.text
    sibling = next(
        block
        for block in next_day.json()["scheduled_blocks"]
        if block["series_id"] == occurrence["series_id"]
    )
    assert sibling["tasks"] == []
    assert sibling["title"] == "Renamed series"
