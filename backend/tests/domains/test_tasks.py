from datetime import UTC, datetime, timedelta

import pytest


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
