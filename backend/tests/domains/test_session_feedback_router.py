from datetime import datetime

import pytest


async def _auth_and_block(client, db, *, status="planned", block_type="focus"):
    from app.core.auth.service import hash_password
    from app.core.models import User
    from app.domains.planner.models import TimeBlock

    user = User(
        email="sfb@e.com",
        password_hash=hash_password("pass123"),  # noqa: S105  # pragma: allowlist secret
        name="S",
    )
    db.add(user)
    await db.flush()

    login = await client.post(
        "/api/auth/login",
        json={"email": "sfb@e.com", "password": "pass123"},  # noqa: S105  # pragma: allowlist secret
    )
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    block = TimeBlock(
        user_id=user.id,
        title="Focus",
        block_type=block_type,
        source="manual",
        starts_at=datetime.fromisoformat("2026-07-03T09:00:00"),
        ends_at=datetime.fromisoformat("2026-07-03T10:00:00"),
        status=status,
    )
    db.add(block)
    await db.flush()
    return headers, block.id


@pytest.mark.asyncio
async def test_post_done_marks_block(client, db):
    headers, block_id = await _auth_and_block(client, db)
    response = await client.post(f"/api/planner/sessions/{block_id}/done", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "done"


@pytest.mark.asyncio
async def test_post_done_rejects_already_done(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    response = await client.post(f"/api/planner/sessions/{block_id}/done", headers=headers)
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_post_feedback_creates(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    response = await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 5, "note": "good"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["focus_rating"] == 4
    assert body["work_rating"] == 5
    assert body["missed_reason"] is None


@pytest.mark.asyncio
async def test_post_missed_feedback_requires_reason(client, db):
    headers, block_id = await _auth_and_block(client, db, status="missed")
    response = await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"note": "next time start earlier"},
    )
    assert response.status_code == 400, response.text


@pytest.mark.asyncio
async def test_post_missed_feedback_persists_reason(client, db):
    headers, block_id = await _auth_and_block(client, db, status="missed")
    response = await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={
            "focus_rating": 2,
            "work_rating": 2,
            "missed_reason": "interrupted",
            "note": "phone call took the slot",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["missed_reason"] == "interrupted"


@pytest.mark.asyncio
async def test_post_feedback_rejects_planned_block(client, db):
    headers, block_id = await _auth_and_block(client, db, status="planned")
    response = await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 5},
    )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_post_feedback_twice_is_409(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    payload = {"focus_rating": 4, "work_rating": 5}
    first = await client.post(
        f"/api/planner/sessions/{block_id}/feedback", headers=headers, json=payload
    )
    assert first.status_code == 200
    second = await client.post(
        f"/api/planner/sessions/{block_id}/feedback", headers=headers, json=payload
    )
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_get_feedback_returns_existing(client, db):
    headers, block_id = await _auth_and_block(client, db, status="missed")
    await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"missed_reason": "interrupted", "note": "phone call"},
    )
    response = await client.get(f"/api/planner/sessions/{block_id}/feedback", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["missed_reason"] == "interrupted"
    assert body["focus_rating"] is None


@pytest.mark.asyncio
async def test_get_feedback_404_when_absent(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    response = await client.get(f"/api/planner/sessions/{block_id}/feedback", headers=headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_patch_feedback_updates(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 3, "work_rating": 3},
    )
    response = await client.patch(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 5},
    )
    assert response.status_code == 200, response.text
    assert response.json()["focus_rating"] == 5


@pytest.mark.asyncio
async def test_delete_feedback_removes(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 5, "work_rating": 5},
    )
    deleted = await client.delete(f"/api/planner/sessions/{block_id}/feedback", headers=headers)
    assert deleted.status_code == 200
    fetched = await client.get(f"/api/planner/sessions/{block_id}/feedback", headers=headers)
    assert fetched.status_code == 404


@pytest.mark.asyncio
async def test_post_feedback_invalid_rating(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    response = await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 9, "work_rating": 5},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_day_read_includes_resolved_block_and_feedback(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/sessions/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 4, "note": "x"},
    )
    response = await client.get("/api/planner/day?date=2026-07-03", headers=headers)
    assert response.status_code == 200, response.text
    blocks = response.json()["scheduled_blocks"]
    matched = [block for block in blocks if block["id"] == block_id]
    assert matched
    assert matched[0]["status"] == "done"
    assert matched[0]["feedback"] is not None
    assert matched[0]["feedback"]["focus_rating"] == 4
