"""Tests for compute_day boundary function and GET /api/planner/day endpoint.

Covers: DayPlan shape, scheduled blocks, unscheduled tasks, gcal passthrough,
generic guideline dow_mask filtering, and cancelled block exclusion.
"""

import pytest

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "compute_day@example.com",
            "password": _TEST_PASSWORD,
            "name": "Compute Day User",
        },
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


@pytest.fixture
def mock_gcal_empty(monkeypatch):
    """Monkeypatch gcal.service.list_events_for_day to return []."""

    async def _mock(db, user_id, d):
        return []

    monkeypatch.setattr("app.domains.planner.compute_day.gcal_list_events", _mock)


# ---- Test 1: Empty DayPlan ----


async def test_compute_day_empty(client, auth_and_user, mock_gcal_empty):
    """No blocks, no tasks, no guidelines -> empty DayPlan."""
    headers, _ = auth_and_user
    res = await client.get("/api/planner/day?date=2026-05-25", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["date"] == "2026-05-25"
    assert body["scheduled_blocks"] == []
    assert body["gcal_events"] == []
    assert body["unscheduled_tasks"] == []
    assert "guidelines" not in body


async def test_day_plan_exposes_only_compact_focus_wellbeing(
    client, auth_and_user, mock_gcal_empty
):
    """The day read pins the compact digital-wellbeing shape the Planner renders."""
    headers, _ = auth_and_user

    res = await client.get("/api/planner/day?date=2026-07-01", headers=headers)

    assert res.status_code == 200, res.text
    wellbeing = res.json()["digital_wellbeing"]
    assert {"segments", "focus_block_compliance", "focus_summary"} <= wellbeing.keys()
    assert "totals" not in wellbeing
    assert "top_distractions" not in wellbeing


# ---- Test 2: Scheduled blocks appear ----


async def test_compute_day_scheduled_blocks(client, auth_and_user, mock_gcal_empty):
    """Create 2 slots for a day, verify they appear in scheduled_blocks."""
    headers, _ = auth_and_user

    # Create slot 1
    await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-26T09:00:00",
            "ends_at": "2026-05-26T10:00:00",
            "effort_category": "deep_work",
        },
    )
    # Create slot 2
    await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "meeting",
            "starts_at": "2026-05-26T10:00:00",
            "ends_at": "2026-05-26T10:30:00",
        },
    )

    created = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "meeting",
            "starts_at": "2026-05-26T11:00:00",
            "ends_at": "2026-05-26T11:30:00",
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["starts_at"] == "2026-05-26T11:00:00+05:30"

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["scheduled_blocks"]) == 3
    # Verify TimeBlockOut shape
    block = body["scheduled_blocks"][0]
    assert "id" in block
    assert "starts_at" in block
    assert "ends_at" in block
    assert "block_type" in block
    assert "source" in block
    assert "status" in block
    assert "life_area" in block
    assert "tasks" in block


async def test_compute_day_includes_late_local_slot_on_same_day(
    client, auth_and_user, mock_gcal_empty
):
    """A late IST planner slot should stay on the same local day after refresh."""
    headers, _ = auth_and_user

    create_res = await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "title": "Late local slot",
            "block_type": "focus",
            "starts_at": "2026-07-09T19:00:00",
            "ends_at": "2026-07-09T20:00:00",
            "source": "manual",
        },
    )
    assert create_res.status_code == 200, create_res.text

    day_res = await client.get("/api/planner/day?date=2026-07-09", headers=headers)
    assert day_res.status_code == 200, day_res.text
    blocks = day_res.json()["scheduled_blocks"]
    late_slot = next(block for block in blocks if block["title"] == "Late local slot")
    assert late_slot["starts_at"] == "2026-07-09T19:00:00+05:30"

    next_day_res = await client.get("/api/planner/day?date=2026-07-10", headers=headers)
    assert next_day_res.status_code == 200, next_day_res.text
    next_day_blocks = next_day_res.json()["scheduled_blocks"]
    assert all(block["title"] != "Late local slot" for block in next_day_blocks)


# ---- Test 3: Unscheduled tasks appear sorted by priority ----


async def test_compute_day_unscheduled_tasks(client, auth_and_user, mock_gcal_empty):
    """Unscheduled tasks appear sorted by priority ASC."""
    headers, _ = auth_and_user

    # Create tasks with different priorities (no scheduled_date)
    await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Low priority task", "priority": 4, "status": "confirmed"},
    )
    await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "High priority task", "priority": 1, "status": "confirmed"},
    )
    await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Medium priority task", "priority": 2, "status": "confirmed"},
    )

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    tasks = body["unscheduled_tasks"]
    assert len(tasks) == 3
    # Should be sorted by priority ascending
    assert tasks[0]["title"] == "High priority task"
    assert tasks[1]["title"] == "Medium priority task"
    assert tasks[2]["title"] == "Low priority task"
    assert tasks[0]["life_area"] == "personal"


async def test_compute_day_unscheduled_tasks_order_by_due_date_within_priority(
    client, auth_and_user, mock_gcal_empty
):
    """The canonical order is priority, then soonest due, with undated rows last."""
    headers, _ = auth_and_user

    for title, due_date in (
        ("No due date", None),
        ("Due later", "2026-05-20"),
        ("Due sooner", "2026-05-10"),
    ):
        payload = {"title": title, "priority": 2, "status": "confirmed"}
        if due_date is not None:
            payload["due_date"] = due_date
        res = await client.post("/api/tasks", headers=headers, json=payload)
        assert res.status_code == 200, res.text

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    assert [t["title"] for t in res.json()["unscheduled_tasks"]] == [
        "Due sooner",
        "Due later",
        "No due date",
    ]


# ---- Test 4: Completed tasks excluded from unscheduled ----


async def test_compute_day_excludes_completed_tasks(client, auth_and_user, mock_gcal_empty):
    """Tasks with completed_at set should NOT appear in unscheduled_tasks."""
    headers, _ = auth_and_user

    # Create a task
    res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Done task", "priority": 1, "status": "confirmed"},
    )
    assert res.status_code == 200, res.text
    task_id = res.json()["id"]

    # Complete the task (setting status to 'done' triggers completed_at)
    await client.patch(
        f"/api/tasks/{task_id}",
        headers=headers,
        json={"status": "done"},
    )

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["unscheduled_tasks"] == []


# ---- Test 5: Scheduled tasks excluded from unscheduled ----


async def test_compute_day_excludes_scheduled_tasks(client, auth_and_user, mock_gcal_empty):
    """Tasks with scheduled_date set should NOT appear in unscheduled_tasks."""
    headers, _ = auth_and_user

    await client.post(
        "/api/tasks",
        headers=headers,
        json={
            "title": "Scheduled task",
            "priority": 1,
            "status": "confirmed",
            "scheduled_date": "2026-05-26",
        },
    )

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["unscheduled_tasks"] == []


# ---- Test 6: GCal events passthrough ----


async def test_compute_day_gcal_passthrough(client, auth_and_user, monkeypatch):
    """Monkeypatch gcal events and verify they appear verbatim."""
    headers, _ = auth_and_user

    mock_events = [
        {
            "id": "gcal-1",
            "summary": "Team standup",
            "start_dt": "2026-05-26T09:00:00+05:30",
            "end_dt": "2026-05-26T09:30:00+05:30",
            "all_day": False,
        },
        {
            "id": "gcal-2",
            "summary": "Lunch",
            "start_dt": "2026-05-26T12:00:00+05:30",
            "end_dt": "2026-05-26T13:00:00+05:30",
            "all_day": False,
        },
    ]

    async def _mock(db, user_id, d):
        return mock_events

    monkeypatch.setattr("app.domains.planner.compute_day.gcal_list_events", _mock)

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["gcal_events"]) == 2
    assert body["gcal_events"][0]["id"] == "gcal-1"
    assert body["gcal_events"][0]["summary"] == "Team standup"
    assert body["gcal_events"][1]["id"] == "gcal-2"


# ---- Test 7: no rule audit ----


async def test_compute_day_has_no_compliance_and_makes_no_model_call(
    client, auth_and_user, mock_gcal_empty, db
):
    """AC12: opening the Planner returns no rule compliance and calls no model."""
    from unittest.mock import patch

    from app.domains.memory.models import Memory

    headers, user_id = auth_and_user
    db.add(
        Memory(
            user_id=user_id,
            text="No meetings before 10",
            category="schedule",
            domain="planning",
            kind="rule",
        )
    )
    await db.flush()

    with patch("app.ai.llm.get_llm_client") as get_client:
        res = await client.get("/api/planner/day?date=2026-05-25", headers=headers)

    assert res.status_code == 200, res.text
    assert "guidelines" not in res.json()
    get_client.assert_not_called()


# ---- Test 8: Cancelled blocks excluded ----


async def test_compute_day_cancelled_blocks_excluded(client, auth_and_user, mock_gcal_empty):
    """Cancelled slot should not appear in scheduled_blocks."""
    headers, _ = auth_and_user

    # Create a slot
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

    # Cancel it
    await client.delete(f"/api/planner/slots/{slot_id}", headers=headers)

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["scheduled_blocks"] == []


# ---- Test 8b: Soft-deleted tasks excluded from unscheduled ----


async def test_compute_day_excludes_soft_deleted_tasks(client, auth_and_user, mock_gcal_empty):
    """A soft-deleted task leaves the rail, exactly like every other task read.

    ``delete_task`` only stamps ``deleted_at`` and leaves the status alone, so the
    rail must exclude deleted rows itself rather than waiting for the 30-day purge.
    """
    headers, _ = auth_and_user

    res = await client.post(
        "/api/tasks",
        headers=headers,
        json={"title": "Deleted task", "priority": 1, "status": "confirmed"},
    )
    assert res.status_code == 200, res.text
    task_id = res.json()["id"]

    delete_res = await client.delete(f"/api/tasks/{task_id}", headers=headers)
    assert delete_res.status_code == 200, delete_res.text

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["unscheduled_tasks"] == []


# ---- Test 9: Invalid date returns 400 ----


async def test_compute_day_invalid_date_returns_400(client, auth_and_user):
    """GET /api/planner/day?date=invalid returns 400."""
    headers, _ = auth_and_user
    res = await client.get("/api/planner/day?date=not-a-date", headers=headers)
    assert res.status_code == 400
    assert "Invalid date" in res.json()["detail"]


# ---- Test 10: No date param uses today ----


async def test_compute_day_no_date_uses_today(client, auth_and_user, mock_gcal_empty):
    """GET /api/planner/day with no date param returns data for user's today."""
    headers, _ = auth_and_user
    res = await client.get("/api/planner/day", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    # Should have a valid date field (user's today)
    assert "date" in body
    assert body["scheduled_blocks"] == []
    assert body["gcal_events"] == []
    assert body["unscheduled_tasks"] is not None
    assert "guidelines" not in body
