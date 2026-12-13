from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.domains.goals.models import Goal
from app.domains.tasks.models import Task
from app.domains.tasks.schemas import TaskFilter
from app.domains.tasks.service import (
    count_backlog,
    count_board_tasks,
    count_tasks,
    count_tasks_for_week,
    create_task,
    delete_task,
    get_task,
    list_backlog,
    list_board_tasks,
    list_tasks,
    list_tasks_for_week,
    plannable_tasks,
    purge_deleted_tasks,
    restore_deleted_tasks,
)


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_task(client, auth_headers):
    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "Write code"})
    assert res.status_code == 200
    assert res.json()["reference_number"] == 1000
    assert res.json()["title"] == "Write code"
    assert res.json()["priority"] == 3
    # User-created tasks land in "confirmed" (backlog), not "pending_review"
    assert res.json()["status"] == "confirmed"
    assert res.json()["life_area"] == "personal"


async def test_create_task_inherits_life_area_from_goal(client, auth_headers):
    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Build product", "category": "career", "life_area": "work"},
    )
    assert goal_res.status_code == 200, goal_res.text

    res = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Ship feature", "goal_id": goal_res.json()["id"]},
    )
    assert res.status_code == 200, res.text
    assert res.json()["life_area"] == "work"


async def test_create_task_with_schedule_gets_scheduled_status(client, auth_headers):
    res = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Timed task", "scheduled_date": "2026-05-03"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"


async def test_list_tasks(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T2", "priority": 1})
    res = await client.get("/api/tasks", headers=auth_headers)
    assert res.status_code == 200
    assert len(res.json()) == 2


async def test_get_task(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    tid = created.json()["id"]
    res = await client.get(f"/api/tasks/{tid}", headers=auth_headers)
    assert res.status_code == 200


async def test_update_task(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    tid = created.json()["id"]
    res = await client.patch(
        f"/api/tasks/{tid}", headers=auth_headers, json={"status": "confirmed"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "confirmed"


async def test_delete_task(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    tid = created.json()["id"]
    res = await client.delete(f"/api/tasks/{tid}", headers=auth_headers)
    assert res.status_code == 200
    assert "tasks" in res.headers.get("x-data-effects", "").split(",")

    # Soft-deleted: gone from the read and the detail route alike.
    assert (await client.get("/api/tasks", headers=auth_headers)).json() == []
    assert (await client.get(f"/api/tasks/{tid}", headers=auth_headers)).status_code == 404


async def test_filter_by_status(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    t2 = await client.post("/api/tasks", headers=auth_headers, json={"title": "T2"})
    await client.patch(
        f"/api/tasks/{t2.json()['id']}", headers=auth_headers, json={"status": "scheduled"}
    )
    res = await client.get("/api/tasks?status=confirmed", headers=auth_headers)
    assert len(res.json()) == 1


async def test_filter_by_status_open_returns_all_non_done(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    t2 = await client.post("/api/tasks", headers=auth_headers, json={"title": "T2"})
    t3 = await client.post("/api/tasks", headers=auth_headers, json={"title": "T3"})
    await client.patch(
        f"/api/tasks/{t2.json()['id']}", headers=auth_headers, json={"status": "scheduled"}
    )
    await client.patch(
        f"/api/tasks/{t3.json()['id']}", headers=auth_headers, json={"status": "done"}
    )

    res = await client.get("/api/tasks?status=open", headers=auth_headers)
    assert res.status_code == 200
    titles = sorted(t["title"] for t in res.json())
    assert titles == ["T1", "T2"]
    assert all(t["id"] != t3.json()["id"] for t in res.json())


async def test_filter_by_status_open_excludes_skipped(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Kept"})
    skipped = await client.post("/api/tasks", headers=auth_headers, json={"title": "Dropped"})
    await client.patch(
        f"/api/tasks/{skipped.json()['id']}", headers=auth_headers, json={"status": "skipped"}
    )

    res = await client.get("/api/tasks?status=open", headers=auth_headers)

    assert [t["title"] for t in res.json()] == ["Kept"]


async def test_filter_by_priority(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T1", "priority": 1})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "T2", "priority": 5})
    res = await client.get("/api/tasks?priority=1", headers=auth_headers)
    assert len(res.json()) == 1
    assert res.json()[0]["priority"] == 1


async def test_tasks_are_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "u1@e.com", "password": "p", "name": "U1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "u2@e.com", "password": "p", "name": "U2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post("/api/tasks", headers=h1, json={"title": "U1 task"})
    await client.post("/api/tasks", headers=h2, json={"title": "U2 task"})
    t1 = await client.get("/api/tasks", headers=h1)
    t2 = await client.get("/api/tasks", headers=h2)
    assert len(t1.json()) == 1 and t1.json()[0]["title"] == "U1 task"
    assert len(t2.json()) == 1 and t2.json()[0]["title"] == "U2 task"


async def test_patch_status_to_done_sets_completed_at_and_logs_event(client, auth_headers):
    created = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Ship it", "scheduled_date": "2026-05-03"},
    )
    tid = created.json()["id"]
    assert created.json()["completed_at"] is None

    res = await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"status": "done"})
    assert res.status_code == 200
    assert res.json()["status"] == "done"
    assert res.json()["completed_at"] is not None

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    assert events.status_code == 200
    transitions = [(e["from_status"], e["to_status"]) for e in events.json()]
    assert ("scheduled", "done") in transitions


async def test_patch_status_out_of_done_clears_completed_at_and_logs_event(client, auth_headers):
    created = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Undo me", "scheduled_date": "2026-05-03"},
    )
    tid = created.json()["id"]

    await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"status": "done"})
    res = await client.patch(
        f"/api/tasks/{tid}", headers=auth_headers, json={"status": "scheduled"}
    )
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"
    assert res.json()["completed_at"] is None

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    transitions = [(e["from_status"], e["to_status"]) for e in events.json()]
    assert ("done", "scheduled") in transitions


async def test_patch_without_status_change_does_not_log_event(client, auth_headers):
    created = await client.post("/api/tasks", headers=auth_headers, json={"title": "Old title"})
    tid = created.json()["id"]

    res = await client.patch(f"/api/tasks/{tid}", headers=auth_headers, json={"title": "New title"})
    assert res.status_code == 200
    assert res.json()["title"] == "New title"

    events = await client.get(f"/api/tasks/{tid}/events", headers=auth_headers)
    assert events.json() == []


async def test_board_returns_all_six_buckets(client, auth_headers):
    res = await client.get("/api/tasks/board", headers=auth_headers)
    assert res.status_code == 200
    body = res.json()
    for key in ["pending_review", "confirmed", "scheduled", "in_progress", "done", "skipped"]:
        assert key in body
        assert isinstance(body[key], list)


async def test_board_buckets_by_status(client, auth_headers):
    # confirmed (via POST without scheduled_date)
    c = await client.post("/api/tasks", headers=auth_headers, json={"title": "In backlog"})
    # scheduled
    s = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Has a date", "scheduled_date": "2026-05-10"},
    )
    # in_progress
    ip = await client.post("/api/tasks", headers=auth_headers, json={"title": "Working"})
    await client.patch(
        f"/api/tasks/{ip.json()['id']}", headers=auth_headers, json={"status": "in_progress"}
    )

    res = await client.get("/api/tasks/board", headers=auth_headers)
    body = res.json()
    assert [t["id"] for t in body["confirmed"]] == [c.json()["id"]]
    assert [t["id"] for t in body["scheduled"]] == [s.json()["id"]]
    assert [t["id"] for t in body["in_progress"]] == [ip.json()["id"]]


async def test_board_done_windowed_to_30_days(client, auth_headers, db):
    from app.domains.tasks.models import Task

    recent = await client.post("/api/tasks", headers=auth_headers, json={"title": "Recent"})
    old = await client.post("/api/tasks", headers=auth_headers, json={"title": "Old"})
    await client.patch(
        f"/api/tasks/{recent.json()['id']}", headers=auth_headers, json={"status": "done"}
    )
    await client.patch(
        f"/api/tasks/{old.json()['id']}", headers=auth_headers, json={"status": "done"}
    )
    # Backdate old to 40 days ago
    old_row = await db.get(Task, old.json()["id"])
    old_row.completed_at = datetime.now(UTC) - timedelta(days=40)
    await db.flush()

    res = await client.get("/api/tasks/board", headers=auth_headers)
    ids = [t["id"] for t in res.json()["done"]]
    assert recent.json()["id"] in ids
    assert old.json()["id"] not in ids


async def test_board_skipped_windowed_to_30_days(client, auth_headers, db):
    from app.domains.tasks.models import Task

    recent = await client.post("/api/tasks", headers=auth_headers, json={"title": "Recent skip"})
    old = await client.post("/api/tasks", headers=auth_headers, json={"title": "Old skip"})
    await client.post(f"/api/tasks/{recent.json()['id']}/skip", headers=auth_headers)
    await client.post(f"/api/tasks/{old.json()['id']}/skip", headers=auth_headers)
    # Backdate old's updated_at to 40 days ago
    old_row = await db.get(Task, old.json()["id"])
    old_row.updated_at = datetime.now(UTC) - timedelta(days=40)
    await db.flush()

    res = await client.get("/api/tasks/board", headers=auth_headers)
    ids = [t["id"] for t in res.json()["skipped"]]
    assert recent.json()["id"] in ids
    assert old.json()["id"] not in ids


async def test_board_scheduled_includes_overdue(client, auth_headers):
    past = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Overdue", "scheduled_date": "2000-01-01"},
    )
    future = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Upcoming", "scheduled_date": "2099-01-01"},
    )

    res = await client.get("/api/tasks/board", headers=auth_headers)
    ids = [t["id"] for t in res.json()["scheduled"]]
    assert past.json()["id"] in ids
    assert future.json()["id"] in ids


async def test_board_is_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register", json={"email": "b1@e.com", "password": "p", "name": "B1"}
    )
    r2 = await client.post(
        "/api/auth/register", json={"email": "b2@e.com", "password": "p", "name": "B2"}
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}
    await client.post("/api/tasks", headers=h1, json={"title": "u1 only"})

    res = await client.get("/api/tasks/board", headers=h2)
    assert res.status_code == 200
    all_tasks = sum(len(v) for v in res.json().values())
    assert all_tasks == 0


async def test_create_task_assigns_initial_rank(client, auth_headers):
    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "T1"})
    assert res.status_code == 200
    assert res.json()["sort_rank"] == 1024


async def test_create_task_appends_to_priority_band(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A", "priority": 2})
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B", "priority": 2})
    assert a.json()["sort_rank"] == 1024
    assert b.json()["sort_rank"] == 2048


async def test_create_task_separate_bands_independent(client, auth_headers):
    p1 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P1", "priority": 1})
    p2 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P2", "priority": 2})
    assert p1.json()["sort_rank"] == 1024
    assert p2.json()["sort_rank"] == 1024


async def test_priority_change_reranks_to_bottom_of_new_band(client, auth_headers):
    # Two P2 tasks already exist
    await client.post("/api/tasks", headers=auth_headers, json={"title": "P2-a", "priority": 2})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "P2-b", "priority": 2})
    # New P3 task
    p3 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P3", "priority": 3})
    p3_id = p3.json()["id"]
    # Promote to P2 — should land at rank 3072 (bottom of P2)
    res = await client.patch(f"/api/tasks/{p3_id}", headers=auth_headers, json={"priority": 2})
    assert res.status_code == 200
    assert res.json()["priority"] == 2
    assert res.json()["sort_rank"] == 3072


async def test_backlog_orders_by_priority_then_sort_rank(client, auth_headers):
    # Create three tasks: priorities 3, 1, 1 in that order.
    # Default rank assignment puts both P1s sequential (1024, 2048).
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A", "priority": 3})
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B", "priority": 1})
    c = await client.post("/api/tasks", headers=auth_headers, json={"title": "C", "priority": 1})
    res = await client.get("/api/tasks/backlog", headers=auth_headers)
    titles = [t["title"] for t in res.json()]
    # Expected: B (P1, rank 1024), C (P1, rank 2048), A (P3, rank 1024)
    assert titles == ["B", "C", "A"]
    _ = (a, b, c)


async def test_board_columns_ordered_by_priority_then_rank(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A", "priority": 3})
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B", "priority": 1})
    res = await client.get("/api/tasks/board", headers=auth_headers)
    confirmed = [t["title"] for t in res.json()["confirmed"]]
    assert confirmed == ["B", "A"]  # P1 before P3
    _ = (a, b)


async def test_reorder_between_two_neighbors_uses_midpoint(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})  # rank 1024
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B"})  # rank 2048
    c = await client.post("/api/tasks", headers=auth_headers, json={"title": "C"})  # rank 3072
    # Move C between A and B → midpoint(1024, 2048) = 1536
    res = await client.post(
        f"/api/tasks/{c.json()['id']}/reorder",
        headers=auth_headers,
        json={"after_task_id": a.json()["id"]},
    )
    assert res.status_code == 200
    assert res.json()["sort_rank"] == 1536
    _ = b


async def test_reorder_to_top_uses_above_band(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})  # rank 1024
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B"})  # rank 2048
    # Drop B at the top — before A.
    res = await client.post(
        f"/api/tasks/{b.json()['id']}/reorder",
        headers=auth_headers,
        json={"before_task_id": a.json()["id"]},
    )
    assert res.status_code == 200
    # New rank = a.rank // 2 = 512
    assert res.json()["sort_rank"] == 512


async def test_reorder_to_bottom_uses_below_band(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})  # rank 1024
    b = await client.post("/api/tasks", headers=auth_headers, json={"title": "B"})  # rank 2048
    # Drop A after B (becomes the new bottom).
    res = await client.post(
        f"/api/tasks/{a.json()['id']}/reorder",
        headers=auth_headers,
        json={"after_task_id": b.json()["id"]},
    )
    assert res.status_code == 200
    # New rank = b.rank + 1024 = 3072
    assert res.json()["sort_rank"] == 3072


async def test_reorder_requires_one_of_before_or_after(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})
    res = await client.post(f"/api/tasks/{a.json()['id']}/reorder", headers=auth_headers, json={})
    assert res.status_code == 400


async def test_reorder_404_when_neighbor_missing(client, auth_headers):
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})
    res = await client.post(
        f"/api/tasks/{a.json()['id']}/reorder",
        headers=auth_headers,
        json={"after_task_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert res.status_code == 404


async def test_reorder_across_band_auto_promotes_priority(client, auth_headers):
    p1 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P1", "priority": 1})
    p3 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P3", "priority": 3})
    # Drop P3 above P1 (cross-band, should auto-promote to P1).
    res = await client.post(
        f"/api/tasks/{p3.json()['id']}/reorder",
        headers=auth_headers,
        json={"before_task_id": p1.json()["id"]},
    )
    assert res.status_code == 200
    assert res.json()["priority"] == 1
    assert res.json()["sort_rank"] == 512  # half of P1's 1024


async def test_reorder_cross_band_logs_event(client, auth_headers):
    p1 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P1", "priority": 1})
    p3 = await client.post("/api/tasks", headers=auth_headers, json={"title": "P3", "priority": 3})
    p3_id = p3.json()["id"]
    await client.post(
        f"/api/tasks/{p3_id}/reorder",
        headers=auth_headers,
        json={"before_task_id": p1.json()["id"]},
    )
    events = await client.get(f"/api/tasks/{p3_id}/events", headers=auth_headers)
    reasons = [e["reason"] for e in events.json()]
    assert "priority_changed_via_reorder" in reasons


async def test_rebalance_triggers_when_gap_collapses(client, auth_headers):
    # Create A and B with default ranks 1024, 2048.
    a = await client.post("/api/tasks", headers=auth_headers, json={"title": "A"})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "B"})
    a_id = a.json()["id"]

    # Force the gap to collapse by repeatedly inserting a probe between A and B.
    probe_ids: list[str] = []
    for i in range(15):
        p = await client.post("/api/tasks", headers=auth_headers, json={"title": f"probe-{i}"})
        pid = p.json()["id"]
        probe_ids.append(pid)
        # Place probe between A and B.
        res = await client.post(
            f"/api/tasks/{pid}/reorder",
            headers=auth_headers,
            json={"after_task_id": a_id},
        )
        assert res.status_code == 200

    # Check final ranks are all positive and strictly increasing within band.
    backlog = await client.get("/api/tasks/backlog", headers=auth_headers)
    ranks = [t["sort_rank"] for t in backlog.json() if t["priority"] == 3]
    assert ranks == sorted(ranks)
    assert all(r > 0 for r in ranks)
    assert len(set(ranks)) == len(ranks)  # all unique


async def test_create_task_declares_tasks_effect(client, auth_headers):
    res = await client.post("/api/tasks", headers=auth_headers, json={"title": "Declare me"})
    assert res.status_code == 200, res.text
    assert "tasks" in res.headers.get("x-data-effects", "").split(",")


# --- TaskFilter: the shared narrowing spine (service seam) -------------------


async def test_list_tasks_filters_by_priority(db, sample_user):
    await create_task(db, sample_user.id, {"title": "High", "priority": 1, "status": "confirmed"})
    await create_task(db, sample_user.id, {"title": "Low", "priority": 5, "status": "confirmed"})

    tasks = await list_tasks(db, sample_user.id, filters=TaskFilter(priority=1))

    assert [t.title for t in tasks] == ["High"]


async def test_list_tasks_filter_keeps_status_narrowing(db, sample_user):
    await create_task(
        db, sample_user.id, {"title": "Open high", "priority": 1, "status": "confirmed"}
    )
    await create_task(db, sample_user.id, {"title": "Done high", "priority": 1, "status": "done"})

    tasks = await list_tasks(db, sample_user.id, filters=TaskFilter(status="open", priority=1))

    assert [t.title for t in tasks] == ["Open high"]


async def test_list_tasks_unfiltered_read_is_unchanged(db, sample_user):
    await create_task(db, sample_user.id, {"title": "A", "priority": 1, "status": "confirmed"})
    await create_task(db, sample_user.id, {"title": "B", "priority": 5, "status": "confirmed"})

    no_filters = await list_tasks(db, sample_user.id)
    empty_filters = await list_tasks(db, sample_user.id, filters=TaskFilter())

    assert {t.title for t in no_filters} == {"A", "B"}
    assert {t.title for t in empty_filters} == {"A", "B"}


async def test_list_board_tasks_filters_by_priority(db, sample_user):
    await create_task(db, sample_user.id, {"title": "High", "priority": 1, "status": "confirmed"})
    await create_task(db, sample_user.id, {"title": "Low", "priority": 5, "status": "confirmed"})

    buckets = await list_board_tasks(db, sample_user.id, filters=TaskFilter(priority=1))

    assert [t.title for t in buckets["confirmed"]] == ["High"]


async def test_list_tasks_for_week_filters_by_priority(db, sample_user):
    week_start = date(2026, 5, 4)
    await create_task(
        db,
        sample_user.id,
        {"title": "High", "priority": 1, "status": "scheduled", "scheduled_date": date(2026, 5, 5)},
    )
    await create_task(
        db,
        sample_user.id,
        {"title": "Low", "priority": 5, "status": "scheduled", "scheduled_date": date(2026, 5, 6)},
    )

    tasks = await list_tasks_for_week(
        db, sample_user.id, week_start, filters=TaskFilter(priority=1)
    )

    assert [t.title for t in tasks] == ["High"]


async def test_list_backlog_filters_by_priority(db, sample_user):
    await create_task(db, sample_user.id, {"title": "High", "priority": 1, "status": "confirmed"})
    await create_task(db, sample_user.id, {"title": "Low", "priority": 5, "status": "confirmed"})

    tasks = await list_backlog(db, sample_user.id, filters=TaskFilter(priority=1))

    assert [t.title for t in tasks] == ["High"]


async def test_counts_report_the_view_before_priority(db, sample_user):
    await create_task(db, sample_user.id, {"title": "C1", "priority": 1, "status": "confirmed"})
    await create_task(db, sample_user.id, {"title": "C5", "priority": 5, "status": "confirmed"})
    await create_task(
        db,
        sample_user.id,
        {"title": "W1", "priority": 1, "status": "scheduled", "scheduled_date": date(2099, 5, 5)},
    )
    await create_task(
        db,
        sample_user.id,
        {"title": "W5", "priority": 5, "status": "scheduled", "scheduled_date": date(2099, 5, 6)},
    )

    list_total = await count_tasks(
        db, sample_user.id, filters=TaskFilter(status="confirmed", priority=1)
    )
    week_total = await count_tasks_for_week(
        db, sample_user.id, date(2099, 5, 4), filters=TaskFilter(priority=1)
    )
    backlog_total = await count_backlog(db, sample_user.id, filters=TaskFilter(priority=1))
    board_total = await count_board_tasks(db, sample_user.id, filters=TaskFilter(priority=1))

    assert list_total == 2
    assert week_total == 2
    assert backlog_total == 2
    assert board_total == 4


async def test_list_tasks_filters_by_life_area(db, sample_user):
    await create_task(
        db, sample_user.id, {"title": "Work", "status": "confirmed", "life_area": "work"}
    )
    await create_task(
        db, sample_user.id, {"title": "Personal", "status": "confirmed", "life_area": "personal"}
    )

    tasks = await list_tasks(db, sample_user.id, filters=TaskFilter(life_area="work"))

    assert [t.title for t in tasks] == ["Work"]


async def test_list_tasks_filters_by_goal_id(db, sample_user):
    goal = Goal(user_id=sample_user.id, name="Ship", category="career", life_area="work")
    db.add(goal)
    await db.flush()
    await create_task(
        db, sample_user.id, {"title": "Linked", "status": "confirmed", "goal_id": goal.id}
    )
    await create_task(db, sample_user.id, {"title": "Unlinked", "status": "confirmed"})

    tasks = await list_tasks(db, sample_user.id, filters=TaskFilter(goal_id=goal.id))

    assert [t.title for t in tasks] == ["Linked"]


async def test_list_tasks_unknown_goal_id_yields_no_matches(db, sample_user):
    await create_task(db, sample_user.id, {"title": "Any", "status": "confirmed"})

    tasks = await list_tasks(db, sample_user.id, filters=TaskFilter(goal_id="does-not-exist"))

    assert tasks == []


async def test_list_tasks_filters_by_due_window(db, sample_user):
    await create_task(
        db,
        sample_user.id,
        {"title": "Before", "status": "confirmed", "due_date": date(2026, 5, 1)},
    )
    await create_task(
        db,
        sample_user.id,
        {"title": "OnLowerBound", "status": "confirmed", "due_date": date(2026, 5, 2)},
    )
    await create_task(
        db,
        sample_user.id,
        {"title": "Inside", "status": "confirmed", "due_date": date(2026, 5, 5)},
    )
    await create_task(
        db,
        sample_user.id,
        {"title": "OnUpperBound", "status": "confirmed", "due_date": date(2026, 5, 10)},
    )

    tasks = await list_tasks(
        db,
        sample_user.id,
        filters=TaskFilter(due_after=date(2026, 5, 2), due_before=date(2026, 5, 10)),
    )

    assert {t.title for t in tasks} == {"OnLowerBound", "Inside"}


async def test_list_tasks_filters_by_unscheduled(db, sample_user):
    await create_task(db, sample_user.id, {"title": "Loose", "status": "confirmed"})
    await create_task(
        db,
        sample_user.id,
        {"title": "Pinned", "status": "scheduled", "scheduled_date": date(2026, 5, 5)},
    )

    tasks = await list_tasks(db, sample_user.id, filters=TaskFilter(unscheduled=True))

    assert [t.title for t in tasks] == ["Loose"]


# --- The plannable day read --------------------------------------------------


async def test_soft_delete_removes_a_task_from_the_plannable_day_read(db, sample_user):
    """The day read excludes a soft-deleted row, not just a completed one."""
    task = await create_task(db, sample_user.id, {"title": "Doomed", "status": "confirmed"})
    day = date(2026, 5, 26)
    assert [t.id for t in await plannable_tasks(db, sample_user.id, day)] == [task.id]

    await delete_task(db, task)

    assert await plannable_tasks(db, sample_user.id, day) == []


async def test_plannable_tasks_owns_the_day_predicate(db, sample_user):
    """Owed today: unscheduled awaiting work, or due/scheduled before today."""
    day = date(2026, 5, 26)
    yesterday = day - timedelta(days=1)
    db.add_all(
        [
            Task(
                user_id=sample_user.id,
                title="Unscheduled confirmed",
                reference_number=1001,
                priority=1,
                status="confirmed",
            ),
            Task(
                user_id=sample_user.id,
                title="Unscheduled pending review",
                reference_number=1002,
                priority=2,
                status="pending_review",
            ),
            Task(
                user_id=sample_user.id,
                title="Scheduled yesterday",
                reference_number=1003,
                priority=3,
                status="scheduled",
                scheduled_date=yesterday,
            ),
            Task(
                user_id=sample_user.id,
                title="Overdue in progress",
                reference_number=1004,
                priority=4,
                status="in_progress",
                due_date=yesterday,
            ),
            Task(
                user_id=sample_user.id,
                title="Scheduled today",
                reference_number=1005,
                priority=1,
                status="scheduled",
                scheduled_date=day,
            ),
            Task(
                user_id=sample_user.id,
                title="Due today in progress",
                reference_number=1006,
                priority=1,
                status="in_progress",
                due_date=day,
            ),
            Task(
                user_id=sample_user.id,
                title="Unscheduled in progress",
                reference_number=1007,
                priority=1,
                status="in_progress",
            ),
            Task(
                user_id=sample_user.id,
                title="Done",
                reference_number=1008,
                priority=1,
                status="done",
                completed_at=datetime.now(UTC),
            ),
            Task(
                user_id=sample_user.id,
                title="Deleted",
                reference_number=1009,
                priority=1,
                status="confirmed",
                deleted_at=datetime.now(UTC),
            ),
        ]
    )
    await db.flush()

    tasks = await plannable_tasks(db, sample_user.id, day)

    assert [t.title for t in tasks] == [
        "Unscheduled confirmed",
        "Unscheduled pending review",
        "Scheduled yesterday",
        "Overdue in progress",
    ]


async def test_plannable_tasks_order_is_priority_due_then_rank(db, sample_user):
    """Canonical order: priority, soonest due (undated last), then band rank."""
    day = date(2026, 5, 26)
    db.add_all(
        [
            Task(
                user_id=sample_user.id,
                title="P2 undated rank 100",
                reference_number=1001,
                priority=2,
                status="confirmed",
                sort_rank=100,
            ),
            Task(
                user_id=sample_user.id,
                title="P2 due 05-10 rank 900",
                reference_number=1002,
                priority=2,
                status="confirmed",
                due_date=date(2026, 5, 10),
                sort_rank=900,
            ),
            Task(
                user_id=sample_user.id,
                title="P2 due 05-20 rank 200",
                reference_number=1003,
                priority=2,
                status="confirmed",
                due_date=date(2026, 5, 20),
                sort_rank=200,
            ),
            Task(
                user_id=sample_user.id,
                title="P2 due 05-20 rank 50",
                reference_number=1004,
                priority=2,
                status="confirmed",
                due_date=date(2026, 5, 20),
                sort_rank=50,
            ),
            Task(
                user_id=sample_user.id,
                title="P1 undated rank 500",
                reference_number=1005,
                priority=1,
                status="confirmed",
                sort_rank=500,
            ),
        ]
    )
    await db.flush()

    tasks = await plannable_tasks(db, sample_user.id, day)

    assert [t.title for t in tasks] == [
        "P1 undated rank 500",
        "P2 due 05-10 rank 900",
        "P2 due 05-20 rank 50",
        "P2 due 05-20 rank 200",
        "P2 undated rank 100",
    ]


async def test_plannable_tasks_composes_with_filter_and_exclude_ids(db, sample_user):
    work = await create_task(
        db, sample_user.id, {"title": "Work", "status": "confirmed", "life_area": "work"}
    )
    personal = await create_task(db, sample_user.id, {"title": "Personal", "status": "confirmed"})
    day = date(2026, 5, 26)

    narrowed = await plannable_tasks(db, sample_user.id, day, filters=TaskFilter(life_area="work"))
    assert [t.id for t in narrowed] == [work.id]

    without_work = await plannable_tasks(db, sample_user.id, day, exclude_ids=[work.id])
    assert [t.id for t in without_work] == [personal.id]

    assert await plannable_tasks(db, sample_user.id, day, exclude_ids=[work.id, personal.id]) == []


async def test_list_tasks_combines_narrowing_filters(db, sample_user):
    await create_task(
        db,
        sample_user.id,
        {
            "title": "Match",
            "status": "confirmed",
            "priority": 1,
            "life_area": "work",
            "due_date": date(2026, 5, 5),
        },
    )
    await create_task(
        db,
        sample_user.id,
        {
            "title": "Wrong due",
            "status": "confirmed",
            "priority": 1,
            "life_area": "work",
            "due_date": date(2026, 5, 20),
        },
    )
    await create_task(
        db,
        sample_user.id,
        {"title": "Wrong priority", "status": "confirmed", "priority": 5, "life_area": "work"},
    )
    await create_task(
        db,
        sample_user.id,
        {"title": "Wrong area", "status": "confirmed", "priority": 1, "life_area": "personal"},
    )

    tasks = await list_tasks(
        db,
        sample_user.id,
        filters=TaskFilter(
            priority=1,
            life_area="work",
            due_after=date(2026, 5, 1),
            due_before=date(2026, 5, 10),
        ),
    )

    assert [t.title for t in tasks] == ["Match"]


async def test_list_tasks_searches_title_and_description(db, sample_user):
    await create_task(db, sample_user.id, {"title": "Write retro notes", "status": "confirmed"})
    await create_task(
        db,
        sample_user.id,
        {"title": "Plan offsite", "description": "Discuss retro format", "status": "confirmed"},
    )
    await create_task(db, sample_user.id, {"title": "Buy milk", "status": "confirmed"})

    tasks = await list_tasks(db, sample_user.id, filters=TaskFilter(query="RETRO"))

    assert {t.title for t in tasks} == {"Write retro notes", "Plan offsite"}


async def test_list_tasks_search_with_no_match_is_empty(db, sample_user):
    await create_task(db, sample_user.id, {"title": "Write retro notes", "status": "confirmed"})

    tasks = await list_tasks(db, sample_user.id, filters=TaskFilter(query="no-such-text"))

    assert tasks == []


# --- X-Total-Count: the request-scoped view size (router seam) ---------------


async def test_list_tasks_response_reports_total_before_priority(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "P1", "priority": 1})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "P5", "priority": 5})

    res = await client.get("/api/tasks?priority=1", headers=auth_headers)

    assert res.status_code == 200
    assert [t["title"] for t in res.json()] == ["P1"]
    assert res.headers["x-total-count"] == "2"


async def test_week_response_filters_and_reports_total(client, auth_headers):
    await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "High", "priority": 1, "scheduled_date": "2026-05-05"},
    )
    await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Low", "priority": 5, "scheduled_date": "2026-05-06"},
    )

    res = await client.get("/api/tasks/week?date=2026-05-04&priority=1", headers=auth_headers)

    assert res.status_code == 200
    assert [t["title"] for t in res.json()] == ["High"]
    assert res.headers["x-total-count"] == "2"


async def test_backlog_response_filters_and_reports_total(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "High", "priority": 1})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Low", "priority": 5})

    res = await client.get("/api/tasks/backlog?priority=1", headers=auth_headers)

    assert res.status_code == 200
    assert [t["title"] for t in res.json()] == ["High"]
    assert res.headers["x-total-count"] == "2"


async def test_board_response_filters_and_reports_total(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "High", "priority": 1})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Low", "priority": 5})

    res = await client.get("/api/tasks/board?priority=1", headers=auth_headers)

    assert res.status_code == 200
    assert [t["title"] for t in res.json()["confirmed"]] == ["High"]
    assert res.headers["x-total-count"] == "2"


async def test_list_response_total_is_view_size_before_narrowing(client, auth_headers):
    await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Work open", "life_area": "work"}
    )
    await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Personal open", "life_area": "personal"}
    )
    done = await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Work done", "life_area": "work"}
    )
    await client.patch(
        f"/api/tasks/{done.json()['id']}", headers=auth_headers, json={"status": "done"}
    )

    res = await client.get("/api/tasks?status=open&life_area=work", headers=auth_headers)

    assert res.status_code == 200
    assert [t["title"] for t in res.json()] == ["Work open"]
    # The view is the open tasks; life_area narrows the body but not the total.
    assert res.headers["x-total-count"] == "2"


async def test_list_response_filters_by_text_query(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Retro prep"})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Buy milk"})

    res = await client.get("/api/tasks?q=retro", headers=auth_headers)

    assert res.status_code == 200
    assert [t["title"] for t in res.json()] == ["Retro prep"]


async def test_list_response_filters_by_due_window_and_unscheduled(client, auth_headers):
    await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "In window", "due_date": "2026-05-05"},
    )
    await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Out of window", "due_date": "2026-05-20"},
    )

    windowed = await client.get(
        "/api/tasks?due_after=2026-05-01&due_before=2026-05-10", headers=auth_headers
    )
    assert [t["title"] for t in windowed.json()] == ["In window"]

    await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Pinned", "scheduled_date": "2026-05-05"}
    )
    unscheduled = await client.get("/api/tasks?unscheduled=true", headers=auth_headers)
    titles = {t["title"] for t in unscheduled.json()}
    assert "Pinned" not in titles
    assert {"In window", "Out of window"} <= titles


async def test_week_response_filters_by_text_query(client, auth_headers):
    await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Retro prep", "scheduled_date": "2026-05-05"},
    )
    await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Buy milk", "scheduled_date": "2026-05-06"},
    )

    res = await client.get("/api/tasks/week?date=2026-05-04&q=retro", headers=auth_headers)

    assert res.status_code == 200
    assert [t["title"] for t in res.json()] == ["Retro prep"]


def test_task_filter_binds_q_and_query():
    """The HTTP param is ``q``; the field and capability name is ``query``."""
    assert TaskFilter.model_validate({"q": "retro"}).query == "retro"
    assert TaskFilter.model_validate({"query": "retro"}).query == "retro"


def test_get_reads_document_the_shared_query_params():
    """The GET routes derive their params from ``TaskFilter`` without drift."""
    from app.main import app

    paths = app.openapi()["paths"]
    shared = {
        "priority",
        "life_area",
        "goal_id",
        "due_after",
        "due_before",
        "created_after",
        "created_before",
        "scheduled_after",
        "scheduled_before",
        "unscheduled",
        "recurring",
        "q",
    }

    def names(path: str) -> set[str]:
        return {p["name"] for p in paths[path]["get"]["parameters"]}

    # Only the list read exposes `status`; the others narrow without it.
    assert names("/api/tasks") == shared | {"status", "completed_on"}
    assert names("/api/tasks/week") == shared | {"date"}
    assert names("/api/tasks/backlog") == shared
    assert names("/api/tasks/board") == shared


def test_capability_filter_schema_keeps_the_query_field_name():
    """Adding the ``q`` alias must not leak into the Assistant's tool schema."""
    from app.ai.capabilities.tasks import BulkUpdateInput

    props = BulkUpdateInput.model_json_schema()["properties"]
    assert "query" in props
    assert "q" not in props


async def test_every_task_view_accepts_the_shared_narrowing_params(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Shared params"})

    narrowing = (
        "priority=2&life_area=work&goal_id=missing"
        "&due_after=2020-01-01&due_before=2030-01-01"
        "&created_after=2020-01-01&created_before=2030-01-01"
        "&scheduled_after=2020-01-01&scheduled_before=2030-01-01"
        "&unscheduled=true&recurring=false&q=shared"
    )
    for url in (
        f"/api/tasks?{narrowing}",
        f"/api/tasks/week?date=2026-05-04&{narrowing}",
        f"/api/tasks/backlog?{narrowing}",
        f"/api/tasks/board?{narrowing}",
    ):
        res = await client.get(url, headers=auth_headers)
        assert res.status_code == 200, (url, res.text)


async def test_status_only_narrows_the_list_view(client, auth_headers):
    # A confirmed task (backlog/board) and a future-scheduled task (week), neither done.
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Backlog item"})
    await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Week item", "scheduled_date": "2030-05-05"},
    )

    # `status` is a list-only param: the other three ignore it instead of
    # narrowing to done (which would empty the view).
    week = await client.get("/api/tasks/week?date=2030-05-04&status=done", headers=auth_headers)
    assert [t["title"] for t in week.json()] == ["Week item"]

    backlog = await client.get("/api/tasks/backlog?status=done", headers=auth_headers)
    assert [t["title"] for t in backlog.json()] == ["Backlog item"]

    board = await client.get("/api/tasks/board?status=done", headers=auth_headers)
    assert [t["title"] for t in board.json()["confirmed"]] == ["Backlog item"]
    assert [t["title"] for t in board.json()["scheduled"]] == ["Week item"]


async def test_ids_is_not_a_query_param_on_the_list_read(client, auth_headers):
    first = await client.post("/api/tasks", headers=auth_headers, json={"title": "First"})
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Second"})

    res = await client.get(f"/api/tasks?ids={first.json()['id']}", headers=auth_headers)

    assert {t["title"] for t in res.json()} == {"First", "Second"}


async def test_board_response_filters_by_life_area(client, auth_headers):
    await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Work item", "life_area": "work"}
    )
    await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Personal item", "life_area": "personal"}
    )

    res = await client.get("/api/tasks/board?life_area=work", headers=auth_headers)

    assert res.status_code == 200
    assert [t["title"] for t in res.json()["confirmed"]] == ["Work item"]


async def test_backlog_response_unknown_goal_is_empty(client, auth_headers):
    await client.post("/api/tasks", headers=auth_headers, json={"title": "Any"})

    res = await client.get("/api/tasks/backlog?goal_id=missing", headers=auth_headers)

    assert res.status_code == 200
    assert res.json() == []


# --- Soft delete, restore, and purge (ADR-0023) ------------------------------


async def test_soft_delete_hides_from_every_read(db, sample_user):
    week_start = date(2026, 5, 4)
    scheduled = await create_task(
        db,
        sample_user.id,
        {"title": "Scheduled", "status": "scheduled", "scheduled_date": date(2026, 5, 5)},
    )
    backlog = await create_task(db, sample_user.id, {"title": "Backlog", "status": "confirmed"})

    await delete_task(db, scheduled)
    await delete_task(db, backlog)

    assert await list_tasks(db, sample_user.id) == []
    assert await get_task(db, sample_user.id, scheduled.id) is None
    assert await get_task(db, sample_user.id, backlog.id) is None
    assert await list_tasks_for_week(db, sample_user.id, week_start) == []
    assert await list_backlog(db, sample_user.id) == []
    buckets = await list_board_tasks(db, sample_user.id)
    assert all(bucket == [] for bucket in buckets.values())

    assert await count_tasks(db, sample_user.id) == 0
    assert await count_tasks_for_week(db, sample_user.id, week_start) == 0
    assert await count_backlog(db, sample_user.id) == 0
    assert await count_board_tasks(db, sample_user.id) == 0


async def test_restore_deleted_brings_task_back_to_every_read(db, sample_user):
    task = await create_task(db, sample_user.id, {"title": "Restore me", "status": "confirmed"})
    await delete_task(db, task)

    restored = await restore_deleted_tasks(db, sample_user.id, [task.id])

    assert [t.id for t in restored] == [task.id]
    recovered = await get_task(db, sample_user.id, task.id)
    assert recovered is not None
    assert recovered.deleted_at is None
    assert [t.title for t in await list_tasks(db, sample_user.id)] == ["Restore me"]
    assert [t.title for t in await list_backlog(db, sample_user.id)] == ["Restore me"]


async def test_restore_deleted_ignores_live_and_foreign_tasks(db, sample_user):
    live = await create_task(db, sample_user.id, {"title": "Live", "status": "confirmed"})

    assert await restore_deleted_tasks(db, sample_user.id, [live.id]) == []
    assert await restore_deleted_tasks(db, sample_user.id, []) == []


async def test_purge_removes_only_rows_deleted_more_than_30_days_ago(db, sample_user):
    from app.domains.tasks.models import Task

    old = await create_task(db, sample_user.id, {"title": "Old", "status": "confirmed"})
    boundary = await create_task(db, sample_user.id, {"title": "Boundary", "status": "confirmed"})
    recent = await create_task(db, sample_user.id, {"title": "Recent", "status": "confirmed"})
    for task in (old, boundary, recent):
        await delete_task(db, task)

    now = datetime.now(UTC)
    old.deleted_at = now - timedelta(days=31)
    boundary.deleted_at = now - timedelta(days=30, seconds=1)
    recent.deleted_at = now - timedelta(days=29)
    await db.flush()

    old_id, boundary_id, recent_id = old.id, boundary.id, recent.id
    purged = await purge_deleted_tasks(db, now=now)

    assert purged == 2
    db.expire_all()

    async def _exists(task_id: str) -> bool:
        row = (await db.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
        return row is not None

    assert not await _exists(old_id)
    assert not await _exists(boundary_id)
    assert await _exists(recent_id)


# --- Created and scheduled windows (Task Filter spec gap) --------------------


async def test_task_filter_applies_created_window_half_open(db, sample_user):
    early = await create_task(db, sample_user.id, {"title": "Early", "status": "confirmed"})
    late = await create_task(db, sample_user.id, {"title": "Late", "status": "confirmed"})
    early.created_at = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    late.created_at = datetime(2026, 2, 15, 12, 0, tzinfo=UTC)
    await db.flush()

    matched = await list_tasks(
        db,
        sample_user.id,
        filters=TaskFilter(created_after=date(2026, 1, 15), created_before=date(2026, 3, 1)),
    )

    assert [task.title for task in matched] == ["Late"]


async def test_task_filter_applies_scheduled_window_half_open(db, sample_user):
    await create_task(
        db,
        sample_user.id,
        {"title": "Scheduled", "status": "scheduled", "scheduled_date": date(2026, 2, 10)},
    )
    await create_task(
        db,
        sample_user.id,
        {"title": "Outside", "status": "scheduled", "scheduled_date": date(2026, 3, 10)},
    )

    matched = await list_tasks(
        db,
        sample_user.id,
        filters=TaskFilter(scheduled_after=date(2026, 2, 1), scheduled_before=date(2026, 3, 1)),
    )

    assert [task.title for task in matched] == ["Scheduled"]


async def test_list_tasks_filters_by_scheduled_window_and_count_clears_it(client, auth_headers):
    await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "In", "scheduled_date": "2026-02-10"}
    )
    await client.post(
        "/api/tasks", headers=auth_headers, json={"title": "Out", "scheduled_date": "2026-03-10"}
    )

    res = await client.get(
        "/api/tasks?scheduled_after=2026-02-01&scheduled_before=2026-03-01", headers=auth_headers
    )

    assert res.status_code == 200
    assert [task["title"] for task in res.json()] == ["In"]
    # X-Total-Count is the view size before the narrowing window is applied.
    assert res.headers["X-Total-Count"] == "2"


def test_view_count_filter_clears_every_field_but_status():
    from app.domains.tasks.service import _view_count_filter

    filters = TaskFilter(
        status="open",
        priority=1,
        life_area="work",
        goal_id="g1",
        due_after=date(2026, 1, 1),
        due_before=date(2026, 2, 1),
        created_after=date(2026, 1, 1),
        created_before=date(2026, 2, 1),
        scheduled_after=date(2026, 1, 1),
        scheduled_before=date(2026, 2, 1),
        unscheduled=True,
        query="x",
        ids=["a"],
    )

    cleared = _view_count_filter(filters)
    assert cleared is not None
    assert cleared.status == "open"
    for field in TaskFilter.model_fields:
        if field != "status":
            assert getattr(cleared, field) is None, field


# --- Completed-by-date read --------------------------------------------------


async def test_list_completed_tasks_by_local_date_range(client, auth_headers, db):
    from app.core.time import today as local_today
    from app.domains.tasks.models import Task

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    today_local = await local_today(db, user_res.json()["id"])

    recent = await client.post("/api/tasks", headers=auth_headers, json={"title": "Done today"})
    await client.post(f"/api/tasks/{recent.json()['id']}/complete", headers=auth_headers)

    old = await client.post("/api/tasks", headers=auth_headers, json={"title": "Done long ago"})
    await client.post(f"/api/tasks/{old.json()['id']}/complete", headers=auth_headers)
    old_row = await db.get(Task, old.json()["id"])
    old_row.completed_at = datetime.now(UTC) - timedelta(days=10)
    await db.flush()

    res = await client.get(
        f"/api/tasks/completed?start={today_local.isoformat()}&end={today_local.isoformat()}",
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    assert [task["title"] for task in res.json()] == ["Done today"]


async def test_list_completed_tasks_excludes_soft_deleted(client, auth_headers, db):
    from app.core.time import today as local_today

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    today_local = await local_today(db, user_res.json()["id"])

    task = await client.post("/api/tasks", headers=auth_headers, json={"title": "Gone"})
    await client.post(f"/api/tasks/{task.json()['id']}/complete", headers=auth_headers)
    await client.delete(f"/api/tasks/{task.json()['id']}", headers=auth_headers)

    res = await client.get(
        f"/api/tasks/completed?start={today_local.isoformat()}&end={today_local.isoformat()}",
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json() == []


async def test_list_tasks_completed_on_local_day(client, auth_headers, db):
    from app.core.time import today as local_today
    from app.domains.tasks.models import Task

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    today_local = await local_today(db, user_res.json()["id"])

    recent = await client.post("/api/tasks", headers=auth_headers, json={"title": "Done today"})
    await client.post(f"/api/tasks/{recent.json()['id']}/complete", headers=auth_headers)

    old = await client.post("/api/tasks", headers=auth_headers, json={"title": "Done long ago"})
    await client.post(f"/api/tasks/{old.json()['id']}/complete", headers=auth_headers)
    old_row = await db.get(Task, old.json()["id"])
    old_row.completed_at = datetime.now(UTC) - timedelta(days=10)
    await db.flush()

    res = await client.get(
        f"/api/tasks?completed_on={today_local.isoformat()}",
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert [task["title"] for task in body] == ["Done today"]
    assert body[0]["completed_at"] is not None
    assert body[0]["goal_name"] is None
    assert res.headers["x-total-count"] == "1"


async def test_list_tasks_completed_on_includes_goal_name(client, auth_headers, db):
    from app.core.time import today as local_today

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    today_local = await local_today(db, user_res.json()["id"])

    goal_res = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Run 3x per week", "category": "career", "life_area": "personal"},
    )
    assert goal_res.status_code == 200, goal_res.text

    task = await client.post(
        "/api/tasks",
        headers=auth_headers,
        json={"title": "Morning run", "goal_id": goal_res.json()["id"]},
    )
    assert task.status_code == 200, task.text
    await client.post(f"/api/tasks/{task.json()['id']}/complete", headers=auth_headers)

    res = await client.get(
        f"/api/tasks/completed?completed_on={today_local.isoformat()}",
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert [task["title"] for task in body] == ["Morning run"]
    assert body[0]["goal_name"] == "Run 3x per week"
