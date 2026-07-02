import pytest

_TEST_PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={
            "email": "learnings@example.com",
            "password": _TEST_PASSWORD,
            "name": "Test",
        },
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_create_learning_and_list_counts(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={
            "title": "Don't put a high bar to start",
            "lesson": "A 30 minute start is still useful momentum.",
            "trigger_pattern": "Waiting for a perfect 1 hour session.",
            "reframe": "Starting small beats skipping.",
            "jarvis_reminder": "Suggest a shorter recovery block.",
            "tags": ["focus", "planning"],
        },
    )
    assert created.status_code == 200, created.text
    learning_id = created.json()["id"]

    evidence = await client.post(
        f"/api/learnings/{learning_id}/evidence",
        headers=auth_headers,
        json={
            "occurred_on": "2026-07-01",
            "polarity": "followed",
            "summary": "Did 30 minutes and got the draft moving.",
            "quote": "30 minutes work got a lot done",
        },
    )
    assert evidence.status_code == 200, evidence.text

    listed = await client.get("/api/learnings", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert len(body) == 1
    assert body[0]["title"] == "Don't put a high bar to start"
    assert body[0]["evidence_counts"] == {
        "followed": 1,
        "drifted": 0,
        "noticed": 0,
    }


async def test_learning_detail_splits_evidence(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Trust yourself at the start", "lesson": "The fear is not evidence."},
    )
    assert created.status_code == 200, created.text
    learning_id = created.json()["id"]

    for occurred_on, polarity in [
        ("2026-07-01", "followed"),
        ("2026-07-03", "drifted"),
        ("2026-07-02", "noticed"),
    ]:
        res = await client.post(
            f"/api/learnings/{learning_id}/evidence",
            headers=auth_headers,
            json={
                "occurred_on": occurred_on,
                "polarity": polarity,
                "summary": f"{polarity} example",
            },
        )
        assert res.status_code == 200, res.text

    detail = await client.get(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert [(e["occurred_on"], e["polarity"]) for e in detail.json()["evidence"]] == [
        ("2026-07-03", "drifted"),
        ("2026-07-02", "noticed"),
        ("2026-07-01", "followed"),
    ]


async def test_archive_hides_learning_from_active_list(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Start smaller", "lesson": "Small starts count."},
    )
    learning_id = created.json()["id"]

    archived = await client.delete(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert archived.status_code == 200, archived.text

    active = await client.get("/api/learnings", headers=auth_headers)
    assert active.status_code == 200, active.text
    assert active.json() == []

    all_items = await client.get("/api/learnings?status=archived", headers=auth_headers)
    assert all_items.status_code == 200, all_items.text
    assert all_items.json()[0]["status"] == "archived"


async def test_invalid_evidence_polarity_rejected(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Start smaller", "lesson": "Small starts count."},
    )
    res = await client.post(
        f"/api/learnings/{created.json()['id']}/evidence",
        headers=auth_headers,
        json={
            "occurred_on": "2026-07-01",
            "polarity": "bad",
            "summary": "invalid",
        },
    )
    assert res.status_code == 422
