"""Money settings writes reach the private facts capture reads (#543 W1fix item 1).

``PUT /api/finance/statement-identity`` and ``PUT /api/finance/statement-password``
still answer with their old shapes, but what they save must land in
``memory.private`` (capture reads only ``private_values``), mapped as the
``2026_11_23`` migration maps the legacy store.

SYNTHETIC: every value below is invented.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.core.models import User
from app.domains.finance import service
from app.domains.finance.capture import card_statements, loan_report
from app.domains.finance.capture.models import FinanceCardStatement, FinanceSourceRecord
from app.domains.memory import private

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
PAN = "FAKEP1234X"  # synthetic  # pragma: allowlist secret
MOBILE = "9876543210"  # synthetic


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
        json={"email": "settings-private@example.com", "password": PASSWORD, "name": "Owner"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    client.headers["Authorization"] = f"Bearer {body['token']}"
    return await db.get(User, body["user"]["id"])


async def _locked_card_statement(db, user_id: str, account_id: str) -> FinanceCardStatement:
    record = FinanceSourceRecord(user_id=user_id, source="gmail", external_message_id="cs-1")
    db.add(record)
    await db.flush()
    row = FinanceCardStatement(
        user_id=user_id,
        source_record_id=record.id,
        account_id=account_id,
        issuer="hdfc",
        status="needs_password",
        attempts=2,
    )
    db.add(row)
    await db.flush()
    return row


async def test_the_identity_form_writes_private_facts_capture_reads(db, client, owner):
    card = await service.create_account(
        db, owner.id, {"name": "HDFC Regalia", "kind": "credit_card", "last4": "1234"}
    )
    blank = await service.create_account(db, owner.id, {"name": "Axis Ace", "kind": "credit_card"})
    locked = await _locked_card_statement(db, owner.id, card.id)
    await db.commit()

    response = await client.put(
        "/api/finance/statement-identity",
        json={
            "first_name": "Asha",
            "last_name": "Rao",
            "date_of_birth": "1990-04-07",
            "pan": PAN.lower(),
            "mobile": f"+91 {MOBILE[:5]} {MOBILE[5:]}",
            # 1234 is the Regalia's; 5678 fits no card but the one with no digits.
            "card_last4s": ["1234", "5678"],
        },
    )

    assert response.status_code == 200, response.text
    identity = response.json()["identity"]
    assert all(identity[name] for name in identity), identity
    for secret in (PAN, PAN.lower(), MOBILE, "1990-04-07", "Asha", "5678"):
        assert secret not in response.text
    facts = await private.private_values(db, owner.id)
    assert facts.first_name == "Asha" and facts.last_name == "Rao"
    assert facts.date_of_birth == date(1990, 4, 7)
    assert facts.pan == PAN and facts.mobile == MOBILE
    assert facts.card_last4 == {card.id: "1234", blank.id: "5678"}
    # The requeue behaviour is unchanged: the locked statement retries.
    await db.refresh(locked)
    assert locked.status == "pending" and locked.attempts == 0

    # Saving the same values again does not churn the private rows.
    before = {state.memory_id for state in await private.private_state(db, owner.id)}
    again = await client.put("/api/finance/statement-identity", json={"pan": PAN})
    assert again.status_code == 200
    after = {state.memory_id for state in await private.private_state(db, owner.id)}
    assert after == before

    # Clearing a field forgets its fact; a cleared card list forgets every card's.
    cleared = await client.put(
        "/api/finance/statement-identity", json={"pan": "", "card_last4s": None}
    )
    assert cleared.status_code == 200
    assert cleared.json()["identity"]["pan_set"] is False
    assert cleared.json()["identity"]["card_last4s_set"] is False
    facts = await private.private_values(db, owner.id)
    assert facts.pan is None and facts.card_last4 == {}
    assert facts.first_name == "Asha"


async def test_a_number_that_fits_no_card_is_not_stored(db, client, owner):
    await service.create_account(
        db, owner.id, {"name": "HDFC Regalia", "kind": "credit_card", "last4": "1234"}
    )
    await db.commit()

    response = await client.put("/api/finance/statement-identity", json={"card_last4s": ["9999"]})

    assert response.status_code == 200
    assert response.json()["identity"]["card_last4s_set"] is False
    assert (await private.private_values(db, owner.id)).card_last4 == {}


async def test_the_password_form_stores_the_accounts_private_password(db, client, owner):
    card = await service.create_account(
        db, owner.id, {"name": "HDFC Regalia", "kind": "credit_card", "last4": "1234"}
    )
    locked = await _locked_card_statement(db, owner.id, card.id)
    await db.commit()
    typed = "Own Pass 1"  # pragma: allowlist secret

    response = await client.put(
        "/api/finance/statement-password", json={"account_id": card.id, "password": typed}
    )

    assert response.status_code == 200, response.text
    assert set(response.json()) == {"identity", "questions"}
    assert typed not in response.text
    facts = await private.private_values(db, owner.id)
    assert facts.statement_password == {card.id: typed}
    [state] = await private.private_state(db, owner.id)
    assert state.label == "HDFC Regalia statement password"
    await db.refresh(locked)
    assert locked.status == "pending"

    cleared = await client.put(
        "/api/finance/statement-password", json={"account_id": card.id, "password": None}
    )
    assert cleared.status_code == 200
    assert (await private.private_values(db, owner.id)).statement_password == {}
