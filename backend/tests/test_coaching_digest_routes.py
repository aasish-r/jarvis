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
