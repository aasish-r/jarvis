from datetime import datetime

import pytest

from app.ai.feedback_learning_extractor import LessonDraft


class _NoLessonLLM:
    """Feedback with a note runs learning extraction; these tests are about the routes."""

    def __init__(self):
        self.calls = 0

    async def complete(self, prompt, response_model=None, system_prompt=None, **_):
        self.calls += 1
        return LessonDraft(extracted=False)


@pytest.fixture(autouse=True)
def learning_llm(monkeypatch):
    llm = _NoLessonLLM()
    monkeypatch.setattr("app.domains.planner.service.get_llm_client", lambda *args, **kwargs: llm)
    return llm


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
async def test_the_old_session_done_and_feedback_post_routes_are_gone(client, db):
    headers, block_id = await _auth_and_block(client, db)
    done = await client.post(f"/api/planner/sessions/{block_id}/done", headers=headers)
    feedback = await client.post(
        f"/api/planner/sessions/{block_id}/feedback", headers=headers, json={}
    )
    assert done.status_code == 404
    assert feedback.status_code == 404


@pytest.mark.asyncio
async def test_complete_then_feedback_is_the_one_resolution_path(client, db):
    headers, block_id = await _auth_and_block(client, db)
    completed = await client.post(f"/api/planner/slots/{block_id}/complete", headers=headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["slot"]["status"] == "done"
    saved = await client.post(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 5},
    )
    assert saved.status_code == 200, saved.text


@pytest.mark.asyncio
async def test_post_feedback_creates(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    response = await client.post(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 5, "note": "good"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["focus_rating"] == 4
    assert body["work_rating"] == 5
    assert "missed_reason" not in body


@pytest.mark.asyncio
async def test_feedback_stating_a_lesson_saves_a_planning_lesson_memory(
    client, db, learning_llm, monkeypatch
):
    """AC16: the owner's quote is kept and no followed/drifted evidence is recorded."""
    from sqlalchemy import select

    from app.domains.memory.models import Memory

    async def complete(prompt, response_model=None, system_prompt=None, **_):
        return LessonDraft(extracted=True, lesson="Focus is better before lunch.")

    monkeypatch.setattr(learning_llm, "complete", complete)
    headers, block_id = await _auth_and_block(client, db, status="done")
    note = "I focus better before lunch"
    response = await client.post(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 5, "work_rating": 5, "note": note},
    )
    assert response.status_code == 200, response.text
    assert "learning_id" not in response.json()

    memory = (await db.execute(select(Memory))).scalar_one()
    assert (memory.domain, memory.kind, memory.source_quote) == ("planning", "lesson", note)
    assert memory.source_ref_type == "session_feedback"


@pytest.mark.asyncio
async def test_editing_the_note_rewrites_its_lesson_instead_of_adding_one(
    client, db, learning_llm, monkeypatch
):
    from sqlalchemy import select

    from app.domains.memory.models import Memory

    lessons = iter(["Focus is better before lunch.", "Focus is best before lunch, after coffee."])

    async def complete(prompt, response_model=None, system_prompt=None, **_):
        return LessonDraft(extracted=True, lesson=next(lessons))

    monkeypatch.setattr(learning_llm, "complete", complete)
    headers, block_id = await _auth_and_block(client, db, status="done")
    url = f"/api/planner/slots/{block_id}/feedback"
    await client.post(
        url, headers=headers, json={"focus_rating": 5, "work_rating": 5, "note": "before lunch"}
    )
    edited = "I focus best before lunch, after coffee"
    response = await client.patch(url, headers=headers, json={"note": edited})
    assert response.status_code == 200, response.text

    active = (await db.execute(select(Memory).where(Memory.status == "active"))).scalars().all()
    assert [(m.text, m.source_quote) for m in active] == [
        ("Focus is best before lunch, after coffee.", edited)
    ]


@pytest.mark.asyncio
async def test_post_feedback_rejects_a_cancelled_block(client, db):
    headers, block_id = await _auth_and_block(client, db, status="cancelled")
    response = await client.post(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 4, "work_rating": 5},
    )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_post_feedback_twice_is_409(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    payload = {"focus_rating": 4, "work_rating": 5}
    first = await client.post(
        f"/api/planner/slots/{block_id}/feedback", headers=headers, json=payload
    )
    assert first.status_code == 200
    second = await client.post(
        f"/api/planner/slots/{block_id}/feedback", headers=headers, json=payload
    )
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_get_feedback_returns_existing(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 3, "work_rating": 4, "note": "phone call"},
    )
    response = await client.get(f"/api/planner/slots/{block_id}/feedback", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["focus_rating"] == 3
    assert body["work_rating"] == 4


@pytest.mark.asyncio
async def test_get_feedback_404_when_absent(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    response = await client.get(f"/api/planner/slots/{block_id}/feedback", headers=headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_patch_feedback_updates(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 3, "work_rating": 3},
    )
    response = await client.patch(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 5},
    )
    assert response.status_code == 200, response.text
    assert response.json()["focus_rating"] == 5


@pytest.mark.asyncio
async def test_delete_feedback_removes(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 5, "work_rating": 5},
    )
    deleted = await client.delete(f"/api/planner/slots/{block_id}/feedback", headers=headers)
    assert deleted.status_code == 200
    fetched = await client.get(f"/api/planner/slots/{block_id}/feedback", headers=headers)
    assert fetched.status_code == 404


@pytest.mark.asyncio
async def test_post_feedback_invalid_rating(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    response = await client.post(
        f"/api/planner/slots/{block_id}/feedback",
        headers=headers,
        json={"focus_rating": 9, "work_rating": 5},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_day_read_includes_resolved_block_and_feedback(client, db):
    headers, block_id = await _auth_and_block(client, db, status="done")
    await client.post(
        f"/api/planner/slots/{block_id}/feedback",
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
