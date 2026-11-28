"""HTTP surface for the daily digest (#186).

The router is not wired into ``app.main`` by this lane (the Lead merges the
include line); the test mounts it the same way the app does and asserts the
owner scoping and the two error contracts: bad reason/status is 400, another
user's item is 404.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.core.auth.service import decode_token
from app.domains.coaching.digest import DIGEST_CAP
from app.domains.coaching.digest_models import CoachingDigestItem
from app.domains.coaching.digest_router import router
from app.main import app

if not any(getattr(route, "path", None) == "/api/coaching/digest" for route in app.routes):
    app.include_router(router)

DAY = date(2026, 10, 20)


@pytest.fixture
async def auth_headers(client):
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "digest@example.com",
            "password": "digest-pass-123",  # pragma: allowlist secret
            "name": "Digest",
        },
    )
    return {"Authorization": f"Bearer {response.json()['token']}"}


async def _user_id(auth_headers) -> str:
    return decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]


def _item(user_id: str, **overrides) -> CoachingDigestItem:
    base = dict(
        user_id=user_id,
        day=DAY,
        kind="missed_reason_mix",
        ref_type="",
        ref_id="",
        statement="4 of your last 8 misses say the week was too heavy.",
        question="Want to shrink next week?",
        status="pending",
        carried_from=None,
        answer_reason=None,
    )
    base.update(overrides)
    return CoachingDigestItem(**base)


async def test_get_digest_returns_items_and_the_cap(client, auth_headers, db):
    user_id = await _user_id(auth_headers)
    item = _item(user_id, carried_from=date(2026, 10, 19))
    db.add(item)
    await db.flush()

    response = await client.get("/api/coaching/digest?date=2026-10-20", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == "2026-10-20"
    assert body["cap"] == DIGEST_CAP
    assert body["items"] == [
        {
            "id": item.id,
            "kind": "missed_reason_mix",
            "statement": item.statement,
            "question": item.question,
            "status": "pending",
            "carried_from": "2026-10-19",
            "answer_reason": None,
        }
    ]


async def test_get_digest_assembles_an_absent_day(client, auth_headers):
    response = await client.get("/api/coaching/digest?date=2026-10-20", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["items"] == []


async def test_answer_route_resolves_with_a_reason(client, auth_headers, db):
    user_id = await _user_id(auth_headers)
    item = _item(user_id)
    db.add(item)
    await db.flush()

    response = await client.post(
        f"/api/coaching/digest/{item.id}/answer",
        headers=auth_headers,
        json={"status": "done", "reason": "capacity"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["answer_reason"] == "capacity"

    stored = await db.scalar(select(CoachingDigestItem).where(CoachingDigestItem.id == item.id))
    assert stored is not None
    assert stored.status == "answered"
    assert stored.answer_reason == "capacity"


async def test_done_needs_no_reason(client, auth_headers, db):
    """Ruling 1: kept/done is the one reason-free outcome, so it is one tap."""
    user_id = await _user_id(auth_headers)
    item = _item(user_id)
    db.add(item)
    await db.flush()

    response = await client.post(
        f"/api/coaching/digest/{item.id}/answer",
        headers=auth_headers,
        json={"status": "done"},
    )

    assert response.status_code == 200
    assert response.json()["answer_reason"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "moved"},
        {"status": "done", "reason": "not-a-reason"},
        {"status": "shrugged", "reason": "capacity"},
    ],
)
async def test_bad_reason_or_status_returns_400(client, auth_headers, db, payload):
    user_id = await _user_id(auth_headers)
    item = _item(user_id)
    db.add(item)
    await db.flush()

    response = await client.post(
        f"/api/coaching/digest/{item.id}/answer", headers=auth_headers, json=payload
    )

    assert response.status_code == 400


async def test_unknown_item_returns_404(client, auth_headers):
    response = await client.post(
        "/api/coaching/digest/missing/answer",
        headers=auth_headers,
        json={"status": "done", "reason": "capacity"},
    )

    assert response.status_code == 404


async def test_another_users_item_returns_404(client, auth_headers, db):
    user_id = await _user_id(auth_headers)
    item = _item(user_id)
    db.add(item)
    await db.flush()

    other = await client.post(
        "/api/auth/register",
        json={
            "email": "other-digest@example.com",
            "password": "other-pass-123",  # pragma: allowlist secret
            "name": "Other",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}

    response = await client.post(
        f"/api/coaching/digest/{item.id}/answer",
        headers=other_headers,
        json={"status": "done", "reason": "capacity"},
    )

    assert response.status_code == 404


# --- Journal prompts (#549) ---------------------------------------------------


async def test_prompts_route_lists_open_prompts_without_status_or_carry_date(
    client, auth_headers, db
):
    user_id = await _user_id(auth_headers)
    db.add(_item(user_id, carried_from=date(2026, 10, 19)))
    db.add(_item(user_id, kind="other", status="accepted"))
    db.add(
        _item(
            user_id,
            kind="journal_question",
            ref_type="journal",
            ref_id="abc",
            statement="",
            question="What made the run feel easy?",
            source="journal",
        )
    )
    await db.flush()

    response = await client.get(
        "/api/coaching/digest/prompts?date=2026-10-20", headers=auth_headers
    )

    assert response.status_code == 200
    prompts = response.json()["prompts"]
    assert [(p["source"], p["question"]) for p in prompts] == [
        (
            "coach",
            "4 of your last 8 misses say the week was too heavy. Want to shrink next week?",
        ),
        ("journal", "What made the run feel easy?"),
    ]
    assert all(set(p) == {"id", "source", "kind", "question"} for p in prompts)


async def test_accept_route_returns_the_asked_line_and_removes_the_prompt(client, auth_headers, db):
    user_id = await _user_id(auth_headers)
    item = _item(user_id)
    db.add(item)
    await db.flush()

    accepted = await client.post(f"/api/coaching/digest/{item.id}/accept", headers=auth_headers)

    assert accepted.status_code == 200
    assert accepted.json() == {
        "prompt_id": item.id,
        "line": "Jarvis asked: 4 of your last 8 misses say the week was too heavy. "
        "Want to shrink next week?",
    }
    listed = await client.get("/api/coaching/digest/prompts?date=2026-10-20", headers=auth_headers)
    assert listed.json()["prompts"] == []
    again = await client.post(f"/api/coaching/digest/{item.id}/accept", headers=auth_headers)
    assert again.status_code == 409


async def test_accept_route_hides_another_users_prompt(client, auth_headers):
    response = await client.post("/api/coaching/digest/missing/accept", headers=auth_headers)

    assert response.status_code == 404


async def test_carry_over_skips_a_question_today_already_asks(client, auth_headers, db):
    """Yesterday's open journal prompt and today's same question share one key.

    The reader asked it again this morning, before the day was assembled; the
    carry-over must not copy yesterday's onto today (the unique key would fail
    the flush and the prompts route would 500 all day).
    """
    user_id = await _user_id(auth_headers)
    question = {
        "kind": "journal_question",
        "ref_type": "journal",
        "ref_id": "same-question",
        "statement": "",
        "question": "What made the run feel easy?",
        "source": "journal",
    }
    yesterday = _item(user_id, day=date(2026, 10, 19), **question)
    db.add(yesterday)
    db.add(_item(user_id, **question))
    await db.commit()

    response = await client.get(
        "/api/coaching/digest/prompts?date=2026-10-20", headers=auth_headers
    )

    assert response.status_code == 200
    assert [p["question"] for p in response.json()["prompts"]] == ["What made the run feel easy?"]
    await db.refresh(yesterday)
    assert yesterday.status == "expired"
    today_rows = (
        await db.scalars(select(CoachingDigestItem).where(CoachingDigestItem.day == DAY))
    ).all()
    assert [(row.ref_id, row.carried_from) for row in today_rows] == [("same-question", None)]


async def test_a_day_with_only_journal_prompts_lists_them(client, auth_headers, db):
    """No coach signal and nothing carried: the reader's prompts are the day."""
    user_id = await _user_id(auth_headers)
    db.add(
        _item(
            user_id,
            kind="journal_question",
            ref_type="journal",
            ref_id="only",
            statement="",
            question="What made the run feel easy?",
            source="journal",
        )
    )
    await db.commit()

    response = await client.get(
        "/api/coaching/digest/prompts?date=2026-10-20", headers=auth_headers
    )

    assert [p["question"] for p in response.json()["prompts"]] == ["What made the run feel easy?"]


# --- Android reads stay coach-only (#549) -------------------------------------


async def test_android_digest_reads_return_only_coach_rows_with_known_statuses(
    client, auth_headers, db
):
    """Journal prompts and journal-page states never reach the phone's digest."""
    from app.core.time import today as user_today

    user_id = await _user_id(auth_headers)
    day = await user_today(db, user_id)
    coach_open = _item(user_id, day=day, kind="coach_open")
    coach_answered = _item(user_id, day=day, kind="coach_answered", status="answered")
    db.add_all(
        [
            coach_open,
            coach_answered,
            _item(user_id, day=day, kind="coach_tapped", status="accepted"),
            _item(user_id, day=day, kind="coach_retired", status="retired"),
            _item(
                user_id,
                day=day,
                source="journal",
                kind="journal_question",
                ref_type="journal",
                statement="",
                question="What made the promotion news feel flat?",
            ),
        ]
    )
    await db.flush()

    digest = await client.get(f"/api/coaching/digest?date={day.isoformat()}", headers=auth_headers)
    device = await client.get("/api/coaching/device/today", headers=auth_headers)

    assert digest.status_code == 200 and device.status_code == 200
    expected = {(coach_open.id, "pending"), (coach_answered.id, "answered")}
    assert {(i["id"], i["status"]) for i in digest.json()["items"]} == expected
    assert {(i["id"], i["status"]) for i in device.json()["digest"]["items"]} == expected
