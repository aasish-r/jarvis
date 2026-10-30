"""Capture HTTP surface: connection lifecycle, callback and the review queue (#330).

Exercised through the authenticated client fixture, so these pin owner scoping,
the wire shapes and effects. The Google boundary is patched; no test touches
Google.
"""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.domains.finance import service as finance_service
from app.domains.finance.capture import mail_client, pipeline, service
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.models import FinanceMailConnection
from tests.domains import finance_capture_fixtures as fixtures

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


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


async def _staged(db, user_id, email=fixtures.AMBIGUOUS_NO_IDENTITY):
    await finance_service.list_heads(db, user_id)
    return await pipeline.ingest_email(db, user_id, email)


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
    assert row["amount_minor"] == 90_000
    assert row["merchant"] == "TOIT"
    assert row["suggested_head_name"] == "Dining"
    assert "hdfcbank.net" in (row["sender"] or "")
    assert row["subject"] == fixtures.AMBIGUOUS_NO_IDENTITY.subject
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
        replace(
            fixtures.AMBIGUOUS_NO_IDENTITY,
            message_id="gmail-hdfc-ambiguous-2",
            body_text="Rs 700.00 spent on your HDFC Bank card at UBER on 27-10-26.",
        ),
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
        f"/api/finance/review/{outcome.candidate_id}/accept",
        headers=other_headers,
        json={},
    )
    assert accept.status_code == 404
    ignore = await client.post(
        f"/api/finance/review/{outcome.candidate_id}/ignore", headers=other_headers
    )
    assert ignore.status_code == 404
    # The first owner still has the staged row.
    assert len((await client.get("/api/finance/review", headers=headers)).json()) == 1


async def test_mail_connection_status_connect_and_disconnect(client, db, auth, monkeypatch):
    headers, user_id = auth

    disconnected = await client.get("/api/finance/mail/connection", headers=headers)
    assert disconnected.status_code == 200
    assert disconnected.json()["status"] == "disconnected"
    assert disconnected.json()["setup_hint"]

    monkeypatch.setattr(
        mail_client,
        "build_authorization_url",
        lambda state: f"https://accounts.google.com/o/oauth2/auth?state={state}",
    )
    connect = await client.get("/api/finance/mail/connect", headers=headers)
    assert connect.status_code == 200
    assert connect.json()["auth_url"].startswith("https://accounts.google.com/o/oauth2/auth")
    assert "state=" in connect.json()["auth_url"]

    db.add(
        FinanceMailConnection(
            user_id=user_id,
            email="money@example.com",
            refresh_token_encrypted=encrypt_secret("refresh-token-1"),
            scopes=" ".join(mail_client.GMAIL_SCOPES),
            label=service.CAPTURE_LABEL,
            status="active",
            connected_at=datetime.now(UTC).replace(tzinfo=None),
        )
    )
    await db.flush()

    active = await client.get("/api/finance/mail/connection", headers=headers)
    assert active.json()["status"] == "active"
    assert active.json()["email"] == "money@example.com"
    assert active.json()["label"] == service.CAPTURE_LABEL

    deleted = await client.delete("/api/finance/mail/connection", headers=headers)
    assert deleted.status_code == 204
    assert (await client.get("/api/finance/mail/connection", headers=headers)).json()[
        "status"
    ] == "disconnected"


async def test_oauth_callback_redirects_to_money_with_a_status(client, auth, monkeypatch):
    headers, user_id = auth  # noqa: RUF100 - registration not required for callback
    monkeypatch.setattr(service, "verify_oauth_state", lambda state: user_id)

    async def fake_connect(db, owner_id, code):  # noqa: ARG001
        return None

    monkeypatch.setattr(service, "connect", fake_connect)
    connected = await client.get("/auth/google/finance/callback?code=abc&state=xyz")
    assert connected.status_code == 302
    assert connected.headers["location"].endswith("/money?gmail=connected")

    cancelled = await client.get("/auth/google/finance/callback?error=access_denied&state=xyz")
    assert cancelled.headers["location"].endswith("/money?gmail=error&reason=user_cancelled")

    def _invalid(state: str) -> str:
        raise ValueError("bad state")

    monkeypatch.setattr(service, "verify_oauth_state", _invalid)
    invalid = await client.get("/auth/google/finance/callback?code=abc&state=bad")
    assert invalid.headers["location"].endswith("/money?gmail=error&reason=invalid_state")


def test_head_not_found_on_accept_is_a_400_but_a_missing_candidate_is_404():
    from app.domains.finance.capture.router import _candidate_error

    assert _candidate_error(ValueError("Head not found.")).status_code == 400
    assert _candidate_error(ValueError("Capture candidate not found.")).status_code == 404
