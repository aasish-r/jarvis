"""Soft delete and Undo for conditions, goals, progress notes and notes (#576).

A delete only hides the row; the restore route brings it back with everything
that hangs off it (episodes, linked tasks, comments).
"""

import pytest

from app.domains.health.models import HealthIssue, HealthOccurrence
from app.domains.tasks.models import Task


@pytest.fixture
async def headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "softdelete@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Soft",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def _condition(client, headers):
    res = await client.post(
        "/api/health/occurrences",
        headers=headers,
        json={
            "domain": "physical",
            "issue_name": "Knee ache",
            "category": "Pain",
            "start_date": "2026-12-01",
            "severity": 4,
            "note": "after the run",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["issue"]["id"], res.json()["occurrence"]["id"]


async def test_deleted_condition_vanishes_and_undo_restores_its_episodes(client, db, headers):
    issue_id, occurrence_id = await _condition(client, headers)

    deleted = await client.delete(f"/api/health/issues/{issue_id}", headers=headers)
    assert deleted.status_code == 204

    listing = await client.get("/api/health/issues?domain=physical&status=all", headers=headers)
    assert listing.json() == []
    detail = await client.get(f"/api/health/issues/{issue_id}", headers=headers)
    assert detail.status_code == 404
    timeline = await client.get("/api/health/timeline", headers=headers)
    assert timeline.json() == []
    # The episode rows are untouched: only the condition is hidden.
    assert await db.get(HealthOccurrence, occurrence_id) is not None

    restored = await client.post(f"/api/health/issues/{issue_id}/restore", headers=headers)
    assert restored.status_code == 200
    detail = await client.get(f"/api/health/issues/{issue_id}", headers=headers)
    assert [o["id"] for o in detail.json()["occurrences"]] == [occurrence_id]
    assert (await db.get(HealthIssue, issue_id)).deleted_at is None


async def test_deleted_condition_leaves_the_health_page(client, headers):
    issue_id, _ = await _condition(client, headers)
    await client.delete(f"/api/health/issues/{issue_id}", headers=headers)

    page = (await client.get("/api/health/page", headers=headers)).json()
    assert page["cards"] == [] and page["resolved"] == []

    await client.post(f"/api/health/issues/{issue_id}/restore", headers=headers)
    page = (await client.get("/api/health/page", headers=headers)).json()
    assert [c["title"] for c in page["cards"]] == ["Knee ache"]


async def test_resolved_conditions_carry_their_id_for_reopen(client, headers):
    issue_id, _ = await _condition(client, headers)
    await client.post(f"/api/health/issues/{issue_id}/resolve", headers=headers)
    page = (await client.get("/api/health/page", headers=headers)).json()
    assert page["resolved"] == [{"id": issue_id, "title": "Knee ache"}]


async def test_logging_a_deleted_condition_again_starts_a_fresh_one(client, headers):
    issue_id, _ = await _condition(client, headers)
    await client.delete(f"/api/health/issues/{issue_id}", headers=headers)
    again, _ = await _condition(client, headers)
    assert again != issue_id


async def test_condition_delete_is_owner_scoped(client, headers):
    issue_id, _ = await _condition(client, headers)
    other = await client.post(
        "/api/auth/register",
        json={
            "email": "other-sd@example.com",
            "password": "secret123",  # pragma: allowlist secret
            "name": "Other",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}
    assert (
        await client.delete(f"/api/health/issues/{issue_id}", headers=other_headers)
    ).status_code == 404


async def test_deleted_goal_is_hidden_and_undo_restores_notes_and_tasks(client, db, headers):
    goal = (
        await client.post("/api/goals", headers=headers, json={"name": "Run", "category": "fit"})
    ).json()
    await client.post(
        f"/api/goals/{goal['id']}/progress",
        headers=headers,
        json={"note": "5k done", "date": "2026-12-10"},
    )
    created = await client.post(
        "/api/tasks", headers=headers, json={"title": "Run 5k", "goal_id": goal["id"]}
    )
    assert created.status_code in (200, 201), created.text

    assert (await client.delete(f"/api/goals/{goal['id']}", headers=headers)).status_code == 200
    assert (await client.get("/api/goals", headers=headers)).json() == []
    assert (await client.get(f"/api/goals/{goal['id']}", headers=headers)).status_code == 404

    restored = await client.post(f"/api/goals/{goal['id']}/restore", headers=headers)
    assert restored.status_code == 200
    assert [g["id"] for g in (await client.get("/api/goals", headers=headers)).json()] == [
        goal["id"]
    ]
    notes = await client.get(f"/api/goals/{goal['id']}/progress", headers=headers)
    assert [n["note"] for n in notes.json()] == ["5k done"]
    linked = await db.get(Task, created.json()["id"])
    assert linked.goal_id == goal["id"]


async def test_progress_note_delete_and_undo(client, headers):
    goal = (
        await client.post("/api/goals", headers=headers, json={"name": "Read", "category": "mind"})
    ).json()
    note = (
        await client.post(
            f"/api/goals/{goal['id']}/progress",
            headers=headers,
            json={"note": "chapter 3", "date": "2026-12-10"},
        )
    ).json()
    url = f"/api/goals/{goal['id']}/progress/{note['id']}"
    assert (await client.delete(url, headers=headers)).status_code == 200
    assert (await client.get(f"/api/goals/{goal['id']}/progress", headers=headers)).json() == []
    assert (await client.delete(url, headers=headers)).status_code == 404
    assert (await client.post(f"{url}/restore", headers=headers)).status_code == 200
    again = await client.get(f"/api/goals/{goal['id']}/progress", headers=headers)
    assert [n["note"] for n in again.json()] == ["chapter 3"]


async def test_note_delete_keeps_comments_and_undo_restores_them(client, headers):
    lst = (await client.post("/api/notes/lists", headers=headers, json={"name": "L"})).json()
    note = (
        await client.post("/api/notes", headers=headers, json={"list_id": lst["id"], "title": "T"})
    ).json()
    comment = await client.post(
        f"/api/comments/notes/{note['id']}/comments", headers=headers, json={"body": "hello"}
    )
    assert comment.status_code in (200, 201), comment.text

    assert (await client.delete(f"/api/notes/{note['id']}", headers=headers)).status_code == 204
    assert (await client.get("/api/notes", headers=headers)).json() == []
    assert (await client.get("/api/notes/tags", headers=headers)).json() == []

    restored = await client.post(f"/api/notes/{note['id']}/restore", headers=headers)
    assert restored.status_code == 200
    assert restored.json()["comment_count"] == 1
    assert [n["id"] for n in (await client.get("/api/notes", headers=headers)).json()] == [
        note["id"]
    ]
