"""Capture HTTP surface: the review queue (#331, phone-only v1).

Exercised through the authenticated client fixture, so these pin owner scoping,
the wire shapes and effects. No Google boundary exists any more.
"""

from datetime import datetime

import pytest

from app.domains.finance import service as finance_service
from app.domains.finance.capture import pipeline

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
RECEIVED = datetime(2026, 10, 26, 14, 0, 0)


async def _auth(client, email: str) -> tuple[dict, str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "name": "Money"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


@pytest.fixture
async def auth(client):
    headers, user_id = await _auth(client, "capture@example.com")
    return headers, user_id


async def _staged(db, user_id, *, external_id="device-staged-1", body=None):
    await finance_service.list_heads(db, user_id)
    return await pipeline.ingest_device_capture(
        db,
        user_id,
        pipeline.RawCapture(
            source="sms",
            external_message_id=external_id,
            sender="HDFCBK",
            subject=None,
            body=body or "Rs 900.00 spent on your HDFC Bank card at TOIT on 26-10-26.",
            received_at=RECEIVED,
        ),
    )


async def test_review_accept_and_ignore_flow(client, db, auth):
    headers, user_id = auth
    outcome = await _staged(db, user_id)

    review = await client.get("/api/finance/review", headers=headers)
    assert review.status_code == 200, review.text
    rows = review.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == outcome.candidate_id
    assert row["status"] == "staged"
    assert row["source"] == "sms"
    assert row["amount_minor"] == 90_000
    assert row["merchant"] == "TOIT"
    assert row["sender"] == "HDFCBK"
    assert "raw" not in row  # evidence body is never on the wire

    accepted = await client.post(
        f"/api/finance/review/{outcome.candidate_id}/accept",
        headers=headers,
        json={"head": "Dining"},
    )
    assert accepted.status_code == 200, accepted.text
    payload = accepted.json()
    assert payload["candidate"]["status"] == "approved"
    assert payload["transaction"]["amount_minor"] == 90_000
    assert payload["transaction"]["head_name"] == "Dining"
    assert "finance" in accepted.headers.get("x-data-effects", "")
    assert (await client.get("/api/finance/review", headers=headers)).json() == []
    transactions = await client.get("/api/finance/transactions", headers=headers)
    assert transactions.json()["count"] == 1

    second = await _staged(
        db,
        user_id,
        external_id="device-staged-2",
        body="Rs 700.00 spent on your HDFC Bank card at UBER on 27-10-26.",
    )
    ignored = await client.post(
        f"/api/finance/review/{second.candidate_id}/ignore", headers=headers
    )
    assert ignored.status_code == 200, ignored.text
    assert ignored.json()["status"] == "ignored"
    assert (await client.get("/api/finance/review", headers=headers)).json() == []


async def test_review_is_owner_scoped(client, db, auth):
    headers, user_id = auth
    outcome = await _staged(db, user_id)
    other_headers, _ = await _auth(client, "not-mine@example.com")

    assert (await client.get("/api/finance/review", headers=other_headers)).json() == []
    accept = await client.post(
        f"/api/finance/review/{outcome.candidate_id}/accept", headers=other_headers, json={}
    )
    assert accept.status_code == 404
    ignore = await client.post(
        f"/api/finance/review/{outcome.candidate_id}/ignore", headers=other_headers
    )
    assert ignore.status_code == 404
    assert len((await client.get("/api/finance/review", headers=headers)).json()) == 1


def test_head_not_found_on_accept_is_a_400_but_a_missing_candidate_is_404():
    from app.domains.finance.capture.router import _candidate_error

    assert _candidate_error(ValueError("Head not found.")).status_code == 400
    assert _candidate_error(ValueError("Capture candidate not found.")).status_code == 404
