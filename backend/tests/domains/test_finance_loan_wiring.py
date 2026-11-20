"""Loans wired in: the email pass, the password endpoint, the identity mobile, names (#541)."""

from datetime import datetime

import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.finance import service
from app.domains.finance.capture import (
    card_statements,
    evidence,
    gmail_client,
    loan_report,
    processor,
)
from app.domains.finance.capture.anonymize import institution_known
from app.domains.finance.capture.models import FinanceLoanReport

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
MOBILE = "9876543210"  # synthetic  # pragma: allowlist secret


class NeverAsked:
    """The model must not be called: triage settles a loan report."""

    model = "none"

    async def complete(self, *args, **kwargs):
        raise AssertionError("a loan report is settled without the model")


@pytest.fixture(autouse=True)
def _no_background_import(monkeypatch):
    async def inline_only(user_id):
        return None

    monkeypatch.setattr(card_statements, "run_user_import", inline_only)
    monkeypatch.setattr(loan_report, "run_user_import", inline_only)


@pytest.fixture
async def owner(db, client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "wiring@example.com", "password": PASSWORD, "name": "Owner"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    client.headers["Authorization"] = f"Bearer {body['token']}"
    return await db.get(User, body["user"]["id"])


def _loan_email(message_id: str):
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender="Bajaj Finserv <noreply@bajajfinserv.in>",
        subject="Loan Against Securities - Holding Statement 4XXXXXX234760",
        received_at=datetime(2026, 11, 15, 6, 0),
        body_text="Dear customer, please find your statement attached.",
        dkim_domain="bajajfinserv.in",
        attachments=(
            gmail_client.AttachmentMeta(
                attachment_id=f"att-{message_id}",
                filename="LAS_Holding_Statement.pdf",
                size=60_000,
                mime="application/pdf",
                part_id="1",
            ),
        ),
    )


async def test_a_loan_report_email_reaches_the_loan_queue(db, owner):
    await evidence.store_email(db, owner.id, _loan_email("w1"))
    await db.commit()
    await processor.process_pending(db, owner.id, llm=NeverAsked())
    rows = (await db.execute(select(FinanceLoanReport))).scalars().all()
    assert [(r.user_id, r.status) for r in rows] == [(owner.id, "pending")]


async def test_the_password_endpoint_takes_a_loan_account(db, client, owner):
    loan = await service.create_account(
        db, owner.id, {"name": "Bajaj LAS", "kind": "loan", "institution": "Bajaj Finserv"}
    )
    await db.commit()
    typed = "lender-pw-1"  # pragma: allowlist secret
    response = await client.put(
        "/api/finance/statement-password", json={"account_id": loan.id, "password": typed}
    )
    assert response.status_code == 200, response.text
    assert typed not in response.text
    await db.refresh(loan)
    assert loan.statement_password_encrypted
    assert typed.encode() not in loan.statement_password_encrypted


async def test_the_password_endpoint_still_refuses_other_accounts(db, client, owner):
    savings = await service.create_account(db, owner.id, {"name": "Savings", "kind": "bank"})
    await db.commit()
    response = await client.put(
        "/api/finance/statement-password", json={"account_id": savings.id, "password": "x"}
    )
    assert response.status_code == 404


async def test_the_registered_mobile_is_write_only(client, owner):
    response = await client.put("/api/finance/statement-identity", json={"mobile": MOBILE})
    assert response.status_code == 200, response.text
    assert response.json()["identity"]["mobile_set"] is True
    assert MOBILE not in response.text
    settings = await client.get("/api/finance/settings")
    assert settings.json()["statement"]["identity"]["mobile_set"] is True
    assert MOBILE not in settings.text
    cleared = await client.put("/api/finance/statement-identity", json={"mobile": None})
    assert cleared.json()["identity"]["mobile_set"] is False


async def test_a_bad_mobile_is_refused_by_field_name(client, owner):
    response = await client.put("/api/finance/statement-identity", json={"mobile": "12"})
    assert response.status_code == 400
    assert "mobile" in response.text


def test_a_lender_name_is_not_a_person_name():
    assert institution_known("Bajaj Finserv")
    assert institution_known("Tata Capital")
    assert not institution_known("Pemberly Nightjar")
