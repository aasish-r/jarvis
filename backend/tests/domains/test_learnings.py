import pytest

from app.domains.learnings.service import active_learnings_context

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


async def test_create_learning_normalizes_tags_like_the_assistant(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={
            "title": "Tag surfaces",
            "lesson": "The web page and the Assistant store the same tags.",
            "tags": [" Focus ", "focus", "", "Focus"],
        },
    )

    assert created.status_code == 200, created.text
    assert created.json()["tags"] == ["Focus"]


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


async def test_active_learnings_context_excludes_archived_items(client, auth_headers, db):
    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]

    active = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Keep starts small", "lesson": "Small starts count."},
    )
    assert active.status_code == 200, active.text

    archived = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Old lesson", "lesson": "This should stay archived."},
    )
    assert archived.status_code == 200, archived.text
    archived_id = archived.json()["id"]

    archived_res = await client.delete(f"/api/learnings/{archived_id}", headers=auth_headers)
    assert archived_res.status_code == 200, archived_res.text

    context = await active_learnings_context(db, user_id)
    assert [item["title"] for item in context] == ["Keep starts small"]


async def test_active_learnings_context_prioritizes_recent_evidence(client, auth_headers, db):
    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]

    created_ids: list[str] = []
    for idx in range(9):
        res = await client.post(
            "/api/learnings",
            headers=auth_headers,
            json={
                "title": f"Learning {idx + 1}",
                "lesson": f"Lesson {idx + 1}",
            },
        )
        assert res.status_code == 200, res.text
        created_ids.append(res.json()["id"])

    evidence_res = await client.post(
        f"/api/learnings/{created_ids[0]}/evidence",
        headers=auth_headers,
        json={
            "occurred_on": "2026-07-02",
            "polarity": "followed",
            "summary": "Fresh evidence for learning 1",
        },
    )
    assert evidence_res.status_code == 200, evidence_res.text

    context = await active_learnings_context(db, user_id)
    assert len(context) == 8
    assert context[0]["title"] == "Learning 1"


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


async def test_update_learning_route_persists_changes(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Start smaller", "lesson": "Small starts count."},
    )
    learning_id = created.json()["id"]

    updated = await client.patch(
        f"/api/learnings/{learning_id}",
        headers=auth_headers,
        json={
            "title": "Start much smaller",
            "status": "archived",
            "tags": ["focus"],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "Start much smaller"
    assert updated.json()["status"] == "archived"
    assert updated.json()["tags"] == ["focus"]


async def test_update_and_delete_evidence_refresh_counts(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Trust the start", "lesson": "The fear is not evidence."},
    )
    learning_id = created.json()["id"]

    evidence = await client.post(
        f"/api/learnings/{learning_id}/evidence",
        headers=auth_headers,
        json={
            "occurred_on": "2026-07-01",
            "polarity": "noticed",
            "summary": "Paused before starting.",
        },
    )
    assert evidence.status_code == 200, evidence.text
    evidence_id = evidence.json()["id"]

    updated = await client.patch(
        f"/api/learnings/{learning_id}/evidence/{evidence_id}",
        headers=auth_headers,
        json={
            "polarity": "followed",
            "summary": "Started anyway.",
            "quote": "The fear passed after five minutes.",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["polarity"] == "followed"
    assert updated.json()["summary"] == "Started anyway."
    assert updated.json()["quote"] == "The fear passed after five minutes."

    detail = await client.get(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["evidence_counts"] == {
        "followed": 1,
        "drifted": 0,
        "noticed": 0,
    }

    deleted = await client.delete(
        f"/api/learnings/{learning_id}/evidence/{evidence_id}",
        headers=auth_headers,
    )
    assert deleted.status_code == 200, deleted.text

    detail_after_delete = await client.get(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert detail_after_delete.status_code == 200, detail_after_delete.text
    assert detail_after_delete.json()["evidence"] == []
    assert detail_after_delete.json()["evidence_counts"] == {
        "followed": 0,
        "drifted": 0,
        "noticed": 0,
    }


async def test_invalid_status_query_rejected(client, auth_headers):
    res = await client.get("/api/learnings?status=bad", headers=auth_headers)
    assert res.status_code == 422


async def test_create_learning_declares_learnings_effect(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Declare the effect", "lesson": "The write names what it dirtied."},
    )
    assert created.status_code == 200, created.text
    assert created.headers.get("x-data-effects") == "learnings"


async def test_foreign_user_cannot_update_learning(client, auth_headers):
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Trust the start", "lesson": "The fear is not evidence."},
    )
    learning_id = created.json()["id"]

    other_user = await client.post(
        "/api/auth/register",
        json={
            "email": "other-learnings@example.com",
            "password": _TEST_PASSWORD,
            "name": "Other",
        },
    )
    other_headers = {"Authorization": f"Bearer {other_user.json()['token']}"}

    updated = await client.patch(
        f"/api/learnings/{learning_id}",
        headers=other_headers,
        json={"title": "Should not work"},
    )
    assert updated.status_code == 404


async def test_approve_learning_suggestion_creates_learning(client, auth_headers, db):
    from app.domains.suggestions.models import Suggestion

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]
    suggestion = Suggestion(
        user_id=user_id,
        type="learning",
        body_text="Don't put a high bar to start",
        parsed_data={
            "title": "Don't put a high bar to start",
            "lesson": "A 30 minute start is still useful momentum.",
            "trigger_pattern": "Waiting for a perfect 1 hour session.",
            "reframe": "Starting small beats skipping.",
            "jarvis_reminder": "Suggest a shorter recovery block.",
            "tags": ["focus", "planning"],
        },
    )
    db.add(suggestion)
    await db.flush()
    suggestion_id = suggestion.id

    approved = await client.post(f"/api/suggestions/{suggestion_id}/approve", headers=auth_headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["created_record"]["table"] == "learnings"

    listed = await client.get("/api/learnings", headers=auth_headers)
    assert listed.json()[0]["title"] == "Don't put a high bar to start"


async def test_approve_learning_suggestion_coerces_blank_tags(client, auth_headers, db):
    from app.domains.suggestions.models import Suggestion

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]
    suggestion = Suggestion(
        user_id=user_id,
        type="learning",
        body_text="Thinking is what I'm avoiding, not work itself",
        parsed_data={
            "title": "Thinking is what I'm avoiding, not work itself",
            "lesson": "Thinking is the workout.",
            "trigger_pattern": "Avoiding the friction of thinking",
            "reframe": "The friction is growth.",
            "jarvis_reminder": "Thinking is the workout.",
            "tags": "",
        },
    )
    db.add(suggestion)
    await db.flush()

    approved = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=auth_headers)
    assert approved.status_code == 200, approved.text

    listed = await client.get("/api/learnings", headers=auth_headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["tags"] == []


async def test_approve_invalid_learning_suggestion_rejected(client, auth_headers, db):
    from app.domains.suggestions.models import Suggestion

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]
    suggestion = Suggestion(
        user_id=user_id,
        type="learning",
        body_text="Invalid learning",
        parsed_data={
            "title": " ",
            "lesson": "   ",
        },
    )
    db.add(suggestion)
    await db.flush()

    res = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=auth_headers)
    assert res.status_code == 400, res.text


async def test_approve_learning_evidence_suggestion_creates_evidence(client, auth_headers, db):
    from app.domains.suggestions.models import Suggestion

    learning = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Start smaller", "lesson": "Small starts count."},
    )
    learning_id = learning.json()["id"]

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]
    suggestion = Suggestion(
        user_id=user_id,
        type="learning_evidence",
        body_text="Skipped because there was no full hour.",
        parsed_data={
            "learning_id": learning_id,
            "occurred_on": "2026-07-01",
            "polarity": "drifted",
            "summary": "Skipped because there was no full hour.",
            "quote": "no full hour",
        },
    )
    db.add(suggestion)
    await db.flush()
    suggestion_id = suggestion.id

    approved = await client.post(f"/api/suggestions/{suggestion_id}/approve", headers=auth_headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["created_record"]["table"] == "learning_evidence"

    detail = await client.get(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert detail.json()["evidence_counts"]["drifted"] == 1


async def test_bulk_approve_skips_invalid_learning_suggestion(client, auth_headers, db):
    from app.domains.suggestions.models import Suggestion

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]
    valid = Suggestion(
        user_id=user_id,
        type="learning",
        body_text="Valid learning",
        parsed_data={
            "title": "Valid learning",
            "lesson": "A valid lesson.",
        },
    )
    invalid = Suggestion(
        user_id=user_id,
        type="learning",
        body_text="Invalid learning",
        parsed_data={
            "title": " ",
            "lesson": "   ",
        },
    )
    db.add_all([valid, invalid])
    await db.flush()

    res = await client.post(
        "/api/suggestions/bulk",
        headers=auth_headers,
        json={
            "actions": [
                {"id": invalid.id, "action": "approve"},
                {"id": valid.id, "action": "approve"},
            ]
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["processed"] == 1


async def test_approve_learning_evidence_suggestion_uses_source_date_when_missing_occurred_on(
    client, auth_headers, db
):
    from datetime import date

    from app.core.models import InputSource
    from app.domains.suggestions.models import Suggestion

    learning = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Start smaller", "lesson": "Small starts count."},
    )
    learning_id = learning.json()["id"]

    user_res = await client.get("/api/auth/me", headers=auth_headers)
    user_id = user_res.json()["id"]
    source = InputSource(
        user_id=user_id,
        type="journal",
        content="Journal reflection",
        date=date(2026, 7, 2),
        extraction_status="done",
    )
    db.add(source)
    await db.flush()

    suggestion = Suggestion(
        user_id=user_id,
        type="learning_evidence",
        body_text="Skipped because there was no full hour.",
        input_source_id=source.id,
        parsed_data={
            "learning_id": learning_id,
            "polarity": "drifted",
            "summary": "Skipped because there was no full hour.",
        },
    )
    db.add(suggestion)
    await db.flush()

    approved = await client.post(f"/api/suggestions/{suggestion.id}/approve", headers=auth_headers)
    assert approved.status_code == 200, approved.text

    detail = await client.get(f"/api/learnings/{learning_id}", headers=auth_headers)
    assert detail.json()["evidence"][0]["occurred_on"] == "2026-07-02"


async def test_list_evidence_by_date_range(client, auth_headers):
    first = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Morning focus", "lesson": "Protect the first block."},
    )
    second = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Move daily", "lesson": "Motion before mood."},
    )
    for learning_id, occurred_on, polarity, summary in [
        (first.json()["id"], "2026-07-01", "followed", "Did the block"),
        (first.json()["id"], "2026-07-03", "drifted", "Skipped it"),
        (second.json()["id"], "2026-07-02", "noticed", "Walked instead"),
    ]:
        res = await client.post(
            f"/api/learnings/{learning_id}/evidence",
            headers=auth_headers,
            json={"occurred_on": occurred_on, "polarity": polarity, "summary": summary},
        )
        assert res.status_code == 200, res.text

    res = await client.get(
        "/api/learnings/evidence?start=2026-07-01&end=2026-07-02",
        headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    # Newest evidence first, and each row carries its learning's title.
    assert [item["occurred_on"] for item in body] == ["2026-07-02", "2026-07-01"]
    assert [item["learning_title"] for item in body] == ["Move daily", "Morning focus"]
    assert body[1]["summary"] == "Did the block"


async def test_list_evidence_is_user_scoped(client, auth_headers):
    other = await client.post(
        "/api/auth/register",
        json={
            "email": "evidence-other@example.com",
            "password": _TEST_PASSWORD,
            "name": "Other",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}
    created = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Mine", "lesson": "Only mine."},
    )
    await client.post(
        f"/api/learnings/{created.json()['id']}/evidence",
        headers=auth_headers,
        json={"occurred_on": "2026-07-01", "polarity": "followed", "summary": "mine"},
    )

    res = await client.get(
        "/api/learnings/evidence?start=2026-07-01&end=2026-07-31",
        headers=other_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json() == []


async def test_list_evidence_by_single_date(client, auth_headers):
    learning = await client.post(
        "/api/learnings",
        headers=auth_headers,
        json={"title": "Morning focus", "lesson": "Protect the first block."},
    )
    learning_id = learning.json()["id"]
    for occurred_on, polarity, summary in [
        ("2026-07-01", "followed", "Did the block"),
        ("2026-07-02", "drifted", "Skipped it"),
        ("2026-07-02", "noticed", "Walked instead"),
    ]:
        res = await client.post(
            f"/api/learnings/{learning_id}/evidence",
            headers=auth_headers,
            json={"occurred_on": occurred_on, "polarity": polarity, "summary": summary},
        )
        assert res.status_code == 200, res.text

    res = await client.get("/api/learnings/evidence?date=2026-07-02", headers=auth_headers)
    assert res.status_code == 200, res.text
    body = res.json()
    # Only the requested day, newest first, each row carrying polarity/summary/title.
    assert [item["occurred_on"] for item in body] == ["2026-07-02", "2026-07-02"]
    assert {item["polarity"] for item in body} == {"drifted", "noticed"}
    assert all(item["learning_title"] == "Morning focus" for item in body)
    assert body[0]["summary"]


async def test_list_evidence_requires_date_or_range(client, auth_headers):
    res = await client.get("/api/learnings/evidence", headers=auth_headers)
    assert res.status_code == 422, res.text

    res = await client.get("/api/learnings/evidence?start=2026-07-01", headers=auth_headers)
    assert res.status_code == 422, res.text
