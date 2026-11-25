"""``POST /api/finance/unlock/reveal``: the password one tried format builds now (#547 T3).

The bell's ``statement_unlock`` password item lists the formats Jarvis tried. On tap
the owner sees the exact password one of them builds from their current private
facts, through the same target, facts and recipe the password answer uses (AC4).
A format whose fact was forgotten answers ``value: null`` naming it (AC5); the
response is never cached (AC8); another owner's account or a format the target
never tried is not found (AC9); and exactly one value comes back (AC10).

Every case also checks that no value reaches a log line.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.models import User
from app.domains.finance.capture import evidence, gmail_client, recipes
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceCasStatement,
    FinanceLoanReport,
    FinanceSourceRecord,
)
from app.domains.finance.capture.unlock_contract import (
    TriedFormat,
    WaitingOnPassword,
    dump_waiting_on,
)
from app.domains.finance.models import FinanceAccount
from app.domains.memory import private

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
FIRST = "Kavya"
DOB = date(1990, 5, 14)
PAN = "ABCDE1234F"  # synthetic  # pragma: allowlist secret
MOBILE = "9876543210"  # synthetic  # pragma: allowlist secret
SOURCE = "https://example.com/card-password"

NAME_DDMM = recipes.Recipe("hdfc_name4_ddmm_upper", ("NAME4_UPPER", "DDMM"))
PAN_ONLY = recipes.Recipe("hdfc_pan_upper", ("PAN_UPPER",))
CAS_PAN = recipes.Recipe("cas_pan_upper", ("PAN_UPPER",))
LOAN_DOB_MOBILE4 = recipes.Recipe("loan_dob_mobile4", ("DDMMYYYY", "MOBILE_LAST4"))

REVEAL = "/api/finance/unlock/reveal"


def _fields(recipe: recipes.Recipe) -> list[str]:
    out: list[str] = []
    for name in recipe.tokens:
        field = recipes.TOKENS[name].field
        if field and field not in out:
            out.append(field)
    return out


def _tried(recipe: recipes.Recipe, source: str | None = SOURCE) -> TriedFormat:
    return TriedFormat(
        format_id=recipe.id,
        label=recipes.label(recipe),
        source_url=source,
        fields_used=_fields(recipe),  # type: ignore[arg-type]
    )


@pytest.fixture
async def owner(db, client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "reveal@example.com", "password": PASSWORD, "name": "Owner"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    client.headers["Authorization"] = f"Bearer {body['token']}"
    await db.commit()
    return SimpleNamespace(id=body["user"]["id"])


async def _account(db, user_id: str, name: str, kind: str, institution: str, last4: str):
    account = FinanceAccount(
        user_id=user_id, name=name, kind=kind, institution=institution, last4=last4
    )
    db.add(account)
    await db.flush()
    return account


async def _record(db, user_id: str, message_id: str, dkim: str) -> str:
    await evidence.store_email(
        db,
        user_id,
        gmail_client.FetchedEmail(
            message_id=message_id,
            sender=f"Statements <statements@{dkim}>",
            subject="Your statement",
            received_at=datetime(2026, 11, 16, 6, 0),
            body_text="Your statement is attached.",
            dkim_domain=dkim,
        ),
    )
    await db.flush()
    record = (
        await db.execute(
            select(FinanceSourceRecord).where(
                FinanceSourceRecord.user_id == user_id,
                FinanceSourceRecord.external_message_id == message_id,
            )
        )
    ).scalar_one()
    return record.id


async def _card_statement(db, user_id, account, message_id, *, tried, dkim="hdfcbank.net"):
    row = FinanceCardStatement(
        user_id=user_id,
        source_record_id=await _record(db, user_id, message_id, dkim),
        issuer="hdfc",
        account_id=account.id,
        status="needs_password",
        received_at=datetime(2026, 11, 16, 6, 0),
        waiting_on=dump_waiting_on(
            WaitingOnPassword(account_id=account.id, tried=[_tried(r) for r in tried])
        ),
    )
    db.add(row)
    await db.flush()
    return row


async def _hdfc_card(db, user_id: str, *, tried=(NAME_DDMM, PAN_ONLY)) -> FinanceAccount:
    card = await _account(db, user_id, "HDFC Regalia", "credit_card", "HDFC Bank", "1234")
    await _card_statement(db, user_id, card, "m1", tried=tried)
    await db.commit()
    return card


async def _facts(db, user_id: str) -> None:
    await private.set_private(db, user_id, "first_name", None, FIRST)
    await private.set_private(db, user_id, "date_of_birth", None, DOB.isoformat())
    await private.set_private(db, user_id, "pan", None, PAN.lower())
    await private.set_private(db, user_id, "mobile", None, MOBILE)
    await db.commit()


def _no_value_logged(caplog, *values: str) -> None:
    text = "\n".join(r.getMessage() for r in caplog.records)
    for value in values:
        assert value not in text


# --- AC4, AC8, AC10: the exact password, once, never cached -------------------------------


async def test_a_card_format_combining_facts_shows_the_built_password(db, client, owner, caplog):
    caplog.set_level(logging.DEBUG)
    await _facts(db, owner.id)
    card = await _hdfc_card(db, owner.id)

    response = await client.post(REVEAL, json={"account_id": card.id, "format_id": NAME_DDMM.id})

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"value": "KAVY1405", "missing": []}  # pragma: allowlist secret
    _no_value_logged(caplog, "KAVY1405", PAN, FIRST)
    assert any("format=hdfc_name4_ddmm_upper" in r.getMessage() for r in caplog.records)


async def test_pan_in_capitals_on_the_depository_cas_shows_the_saved_pan(db, client, owner, caplog):
    caplog.set_level(logging.DEBUG)
    await _facts(db, owner.id)
    cas = FinanceCasStatement(
        user_id=owner.id,
        source_record_id=await _record(db, owner.id, "c1", "nsdl.co.in"),
        cas_kind="nsdl",
        status="needs_password",
        waiting_on=dump_waiting_on(
            WaitingOnPassword(cas_scope="cas:depository", tried=[_tried(CAS_PAN)])
        ),
    )
    db.add(cas)
    await db.commit()

    response = await client.post(
        REVEAL, json={"cas_scope": "cas:depository", "format_id": "cas_pan_upper"}
    )

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"value": PAN, "missing": []}
    _no_value_logged(caplog, PAN, PAN.lower())


async def test_a_cas_scope_with_nothing_waiting_still_builds_from_the_cas_formats(
    db, client, owner
):
    await _facts(db, owner.id)

    response = await client.post(
        REVEAL, json={"cas_scope": "cas:rta", "format_id": "cas_pan_upper"}
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"value": PAN, "missing": []}


async def test_a_loan_format_shows_the_built_password(db, client, owner, caplog):
    caplog.set_level(logging.DEBUG)
    await _facts(db, owner.id)
    loan = await _account(db, owner.id, "Bajaj Personal Loan", "loan", "Bajaj Finserv", "4321")
    report = FinanceLoanReport(
        user_id=owner.id,
        source_record_id=await _record(db, owner.id, "l1", "bajajfinserv.in"),
        lender="Bajaj Finserv",
        account_id=loan.id,
        status="needs_password",
        received_at=datetime(2026, 11, 15, 6, 0),
        waiting_on=dump_waiting_on(
            WaitingOnPassword(account_id=loan.id, tried=[_tried(LOAN_DOB_MOBILE4)])
        ),
    )
    db.add(report)
    await db.commit()

    response = await client.post(
        REVEAL, json={"account_id": loan.id, "format_id": LOAN_DOB_MOBILE4.id}
    )

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    built = "140519903210"  # pragma: allowlist secret
    assert response.json() == {"value": built, "missing": []}
    _no_value_logged(caplog, built, MOBILE)


async def test_a_reveal_stores_nothing_and_leaves_the_statement_waiting(db, client, owner):
    await _facts(db, owner.id)
    card = await _hdfc_card(db, owner.id)
    before = await private.private_state(db, owner.id)

    response = await client.post(REVEAL, json={"account_id": card.id, "format_id": PAN_ONLY.id})

    assert response.json() == {"value": PAN, "missing": []}
    after = await private.private_state(db, owner.id)
    assert [(s.field, s.memory_id) for s in after] == [(s.field, s.memory_id) for s in before]
    db.expire_all()
    [row] = (await db.execute(select(FinanceCardStatement))).scalars().all()
    assert row.status == "needs_password"


# --- AC5: a forgotten fact ---------------------------------------------------------------


async def test_a_format_whose_fact_was_forgotten_names_it_and_shows_nothing(db, client, owner):
    await _facts(db, owner.id)
    card = await _hdfc_card(db, owner.id)
    assert await private.forget_private(db, owner.id, "date_of_birth", None)
    await db.commit()

    response = await client.post(REVEAL, json={"account_id": card.id, "format_id": NAME_DDMM.id})

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"value": None, "missing": ["date_of_birth"]}


# --- AC9: not the owner's, or not a format tried ------------------------------------------


async def test_a_researched_format_naming_an_unknown_token_shows_nothing(db, client, owner):
    """A web-researched format can name a token Jarvis cannot build: no 500, no value."""
    from app.domains.finance.capture.models import StatementFormat  # noqa: PLC0415

    await _facts(db, owner.id)
    row = StatementFormat(
        issuer="HDFC Bank",
        kind="card",
        recipe=["NAME4_UPPER", "DOB_SOMETHING_NEW"],
        label="first 4 letters of your name + something new",
        origin="research",
    )
    db.add(row)
    await db.flush()
    odd = TriedFormat(format_id=row.id, label=row.label, source_url=SOURCE, fields_used=[])
    card = await _account(db, owner.id, "HDFC Regalia", "credit_card", "HDFC Bank", "1234")
    await _card_statement(db, owner.id, card, "m-odd", tried=())
    statement = (
        await db.execute(
            select(FinanceCardStatement).where(FinanceCardStatement.account_id == card.id)
        )
    ).scalar_one()
    statement.waiting_on = dump_waiting_on(WaitingOnPassword(account_id=card.id, tried=[odd]))
    await db.commit()

    response = await client.post(REVEAL, json={"account_id": card.id, "format_id": row.id})

    assert response.status_code == 200, response.text
    assert response.json() == {"value": None, "missing": []}


async def test_another_owners_account_is_not_found(db, client, owner):
    other = User(email="other@example.com", name="Other", password_hash="x")
    db.add(other)
    await db.flush()
    await _facts(db, other.id)
    theirs = await _hdfc_card(db, other.id)

    response = await client.post(REVEAL, json={"account_id": theirs.id, "format_id": NAME_DDMM.id})

    assert response.status_code == 404
    assert response.json()["detail"] == "Account not found."
    assert "KAVY" not in response.text


async def test_a_format_the_target_never_tried_is_not_found(db, client, owner):
    await _facts(db, owner.id)
    card = await _hdfc_card(db, owner.id, tried=(NAME_DDMM,))

    for format_id in ("hdfc_pan_upper", "cas_pan_upper", "no-such-format"):
        response = await client.post(REVEAL, json={"account_id": card.id, "format_id": format_id})
        assert response.status_code == 404, format_id
        assert PAN not in response.text


async def test_a_request_naming_both_or_neither_target_is_refused(db, client, owner):
    both = await client.post(
        REVEAL, json={"account_id": "x", "cas_scope": "cas:rta", "format_id": "cas_pan_upper"}
    )
    neither = await client.post(REVEAL, json={"format_id": "cas_pan_upper"})
    unknown = await client.post(REVEAL, json={"cas_scope": "cas:other", "format_id": "x"})
    assert (both.status_code, neither.status_code, unknown.status_code) == (422, 422, 422)
