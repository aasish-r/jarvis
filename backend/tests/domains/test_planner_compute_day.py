"""Tests for compute_day boundary function and GET /api/planner/day endpoint.

Covers: DayPlan shape, scheduled blocks, unscheduled tasks, gcal passthrough,
time_budget (daily + weekly), rule violations, dow_mask filtering, and cancelled
block exclusion.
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
    assert body["guidelines"] == []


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
            "block_type": "break",
            "starts_at": "2026-05-26T10:00:00",
            "ends_at": "2026-05-26T10:30:00",
        },
    )

    res = await client.get("/api/planner/day?date=2026-05-26", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["scheduled_blocks"]) == 2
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


# ---- Test 7: Time budget daily ----


async def test_compute_day_time_budget_daily(client, auth_and_user, mock_gcal_empty):
    """Daily time_budget guideline: current_minutes computed from slot durations."""
    headers, _ = auth_and_user

    # Create a guideline: 240 min deep_work daily
    await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 240,
                "period": "daily",
            },
            "dow_mask": "MTWTFSS",
        },
    )

    # Create a 2-hour deep_work slot on May 26 (Monday)
    await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-25T03:30:00",  # 09:00 IST = 03:30 UTC
            "ends_at": "2026-05-25T05:30:00",  # 11:00 IST = 05:30 UTC
            "effort_category": "deep_work",
        },
    )

    res = await client.get("/api/planner/day?date=2026-05-25", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    guidelines = body["guidelines"]
    assert len(guidelines) == 1
    g = guidelines[0]
    assert g["kind"] == "time_budget"
    assert g["dow_applies_today"] is True
    assert g["time_budget"]["category"] == "deep_work"
    assert g["time_budget"]["target_minutes"] == 240
    assert g["time_budget"]["current_minutes"] == 120.0


# ---- Test 8: Time budget weekly ----


async def test_compute_day_time_budget_weekly(client, auth_and_user, mock_gcal_empty):
    """Weekly time_budget: sum across whole week with days_elapsed/remaining."""
    headers, _ = auth_and_user

    # Create a weekly guideline: 600 min exercise per week
    await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "exercise",
                "target_minutes": 600,
                "period": "weekly",
            },
            "dow_mask": "MTWTFSS",
        },
    )

    # Create slots on Monday and Wednesday of the same week
    # Monday May 25 (03:30-04:30 UTC = 1h)
    await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "personal",
            "starts_at": "2026-05-25T03:30:00",
            "ends_at": "2026-05-25T04:30:00",
            "effort_category": "exercise",
        },
    )
    # Wednesday May 27 (03:30-05:30 UTC = 2h)
    await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "personal",
            "starts_at": "2026-05-27T03:30:00",
            "ends_at": "2026-05-27T05:30:00",
            "effort_category": "exercise",
        },
    )

    # Query for Wednesday May 27 (day 3 of week, days_elapsed=3)
    res = await client.get("/api/planner/day?date=2026-05-27", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    guidelines = body["guidelines"]
    assert len(guidelines) == 1
    g = guidelines[0]
    assert g["kind"] == "time_budget"
    assert g["time_budget"]["period"] == "weekly"
    # Both Monday (60 min) and Wednesday (120 min) should count
    assert g["time_budget"]["current_minutes"] == 180.0
    assert g["time_budget"]["week_start"] == "2026-05-25"
    assert g["time_budget"]["days_elapsed"] == 3
    assert g["time_budget"]["days_remaining"] == 4


# ---- Test 9: Rule violation ----


async def test_compute_day_rule_violation(client, auth_and_user, mock_gcal_empty):
    """Rule guideline: time_block starting after end_time triggers violation."""
    headers, _ = auth_and_user

    # Create a "no_meetings_after 14:00" rule
    await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "rule",
            "params": {
                "kind": "rule",
                "type": "no_meetings_after",
                "start_time": "14:00",
            },
            "dow_mask": "MTWTFSS",
        },
    )

    # Create a task block starting at 15:00 IST (09:30 UTC)
    await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "task",
            "starts_at": "2026-05-25T09:30:00",  # 15:00 IST
            "ends_at": "2026-05-25T10:30:00",  # 16:00 IST
            "effort_category": "deep_work",
        },
    )

    res = await client.get("/api/planner/day?date=2026-05-25", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    guidelines = body["guidelines"]
    assert len(guidelines) == 1
    g = guidelines[0]
    assert g["kind"] == "rule"
    assert g["rule"]["type"] == "no_meetings_after"
    assert len(g["rule_violations"]) == 1
    violation = g["rule_violations"][0]
    assert violation["time_block_id"] is not None
    assert "15:00" in violation["reason"]


# ---- Test 10: dow_mask inactive ----


async def test_compute_day_dow_mask_inactive(client, auth_and_user, mock_gcal_empty):
    """Guideline with dow_mask making today inactive -> dow_applies_today=False."""
    headers, _ = auth_and_user

    # May 25, 2026 is a Monday (weekday_index=0)
    # Set dow_mask to have Monday as inactive: "-TWTFSS"
    await client.post(
        "/api/guidelines",
        headers=headers,
        json={
            "kind": "time_budget",
            "params": {
                "kind": "time_budget",
                "category": "deep_work",
                "target_minutes": 240,
                "period": "daily",
            },
            "dow_mask": "-TWTFSS",
        },
    )

    # Create a deep_work slot to verify it doesn't count when day is inactive
    await client.post(
        "/api/planner/slots",
        headers=headers,
        json={
            "block_type": "focus",
            "starts_at": "2026-05-25T03:30:00",
            "ends_at": "2026-05-25T05:30:00",
            "effort_category": "deep_work",
        },
    )

    res = await client.get("/api/planner/day?date=2026-05-25", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    guidelines = body["guidelines"]
    assert len(guidelines) == 1
    g = guidelines[0]
    assert g["dow_applies_today"] is False
    assert g["time_budget"]["current_minutes"] == 0.0


# ---- Test 11: Cancelled blocks excluded ----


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


# ---- Test 12: Invalid date returns 400 ----


async def test_compute_day_invalid_date_returns_400(client, auth_and_user):
    """GET /api/planner/day?date=invalid returns 400."""
    headers, _ = auth_and_user
    res = await client.get("/api/planner/day?date=not-a-date", headers=headers)
    assert res.status_code == 400
    assert "Invalid date" in res.json()["detail"]


# ---- Test 13: No date param uses today ----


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
    assert body["guidelines"] == []
