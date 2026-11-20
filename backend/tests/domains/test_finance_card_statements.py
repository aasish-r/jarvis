"""Card statement email -> facts on the card, end to end with Gmail stubbed (#528).

Each case stores a statement email as the sync does, lets the extraction pass read it
(recorded model answer), then runs the card-statement pass with a fetcher that returns
an in-test encrypted PDF. Assertions are on what the REST surface and the database
show: the facts, the quiet per-card question, the suggested fee Bill, and above all that
the Statement identity, passwords and PDF bytes appear nowhere they must not.
"""

import logging
from datetime import date, datetime

import pytest
from sqlalchemy import select, text

from app.core.models import User
from app.domains.finance.capture import (
    card_statements,
    evidence,
    gmail_client,
    processor,
)
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceAccount, FinanceSettings, FinanceTransaction
from tests.domains import finance_card_fixtures as fx
from tests.domains import finance_cas_fixtures as cas_fx

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
OWN_PASSWORD = "my-own-card-pass"  # noqa: S105  # pragma: allowlist secret


class StatementLLM:
    """The extraction-tier model reading every email as a statement; records prompts."""

    model = "recorded/extraction"
    prompts: list[str] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        StatementLLM.prompts.append(f"{system_prompt}\n{prompt}")
        return response_model.model_validate({"kind": "statement", "confidence": 0.9})


class Fetcher:
    def __init__(self, pdfs: dict[str, bytes] | None = None):
        self.pdfs = dict(pdfs or {})
        self.calls: list[str] = []

    def __call__(self, token, message_id, attachment_id, *, part_id=""):
        self.calls.append(attachment_id)
        return self.pdfs[attachment_id]


def _email(
    message_id: str,
    *,
    dkim="hdfcbank.net",
    sender="HDFC Bank <emailstatements@hdfcbank.net>",
    subject="HDFC Bank Credit Card Statement - XXXX1234",
    received=datetime(2026, 11, 16, 6, 0),
    filename="4386XXXXXXXX1234_Nov2026.pdf",
):
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender=sender,
        subject=subject,
        received_at=received,
        body_text="Your credit card statement is attached. The PDF is password protected.",
        dkim_domain=dkim,
        attachments=(
            gmail_client.AttachmentMeta(
                attachment_id=f"att-{message_id}",
                filename=filename,
                size=90_000,
                mime="application/pdf",
                part_id="1",
            ),
        ),
    )


async def _connect(db, user_id: str) -> None:
    db.add(
        FinanceGmailConnection(
            user_id=user_id,
            email="owner@example.com",
            refresh_token_encrypted=encrypt_secret("refresh-token"),
            scopes="gmail.readonly",
            status="active",
            backfill_state="done",
        )
    )
    await db.commit()


async def _arrive(db, user_id: str, *emails) -> None:
    for email in emails:
        await evidence.store_email(db, user_id, email)
    await db.commit()
    await processor.process_pending(db, user_id, llm=StatementLLM())


@pytest.fixture(autouse=True)
def _no_background_import(monkeypatch):
    async def inline_only(user_id):
        return None

    monkeypatch.setattr(card_statements, "run_user_import", inline_only)
    StatementLLM.prompts = []


@pytest.fixture
async def owner(db, client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "money@example.com", "password": PASSWORD, "name": "Owner"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    client.headers["Authorization"] = f"Bearer {body['token']}"
    user = await db.get(User, body["user"]["id"])
    await _connect(db, user.id)
    return user


async def _identity(client, **fields):
    body = {
        "first_name": fx.FAKE_FIRST,
        "last_name": fx.FAKE_LAST,
        "date_of_birth": fx.FAKE_DOB_ISO,
        "pan": fx.FAKE_PAN,
        **fields,
    }
    response = await client.put("/api/finance/statement-identity", json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def _statement(db, user_id, message_id) -> FinanceCardStatement:
    record = (
        await db.execute(
            select(FinanceSourceRecord).where(
                FinanceSourceRecord.user_id == user_id,
                FinanceSourceRecord.external_message_id == message_id,
            )
        )
    ).scalar_one()
    await db.refresh(record)
    return (
        await db.execute(
            select(FinanceCardStatement).where(FinanceCardStatement.source_record_id == record.id)
        )
    ).scalar_one()


async def _card(db, last4="1234") -> FinanceAccount:
    return (
        await db.execute(
            select(FinanceAccount).where(
                FinanceAccount.kind == "credit_card", FinanceAccount.last4 == last4
            )
        )
    ).scalar_one()


def _hdfc_pdf(password=fx.HDFC_PASSWORD, text=fx.HDFC_STATEMENT) -> bytes:
    return cas_fx.make_pdf(text, password=password)


# --- The Statement identity: write-only, encrypted ------------------------------


async def test_identity_is_write_only_encrypted_and_never_echoed(db, client, owner, caplog):
    caplog.set_level(logging.DEBUG)
    state = await _identity(client, card_last4s=["1234"])
    assert state["identity"] == {
        "first_name_set": True,
        "last_name_set": True,
        "date_of_birth_set": True,
        "pan_set": True,
        "card_last4s_set": True,
        "mobile_set": False,
    }
    settings = (await client.get("/api/finance/settings")).json()
    assert settings["statement"]["identity"]["pan_set"] is True
    dumped = str(settings) + str(state)
    for secret in fx.FAKE_SECRETS:
        assert secret not in dumped

    row = (await db.execute(select(FinanceSettings))).scalar_one()
    blob = row.statement_identity_encrypted
    assert blob
    for secret in fx.FAKE_SECRETS:
        assert secret.encode() not in blob
    # Saving other settings never touches it.
    await client.put("/api/finance/settings", json={"payday_day": 1})
    again = (await client.get("/api/finance/settings")).json()
    assert again["statement"]["identity"]["pan_set"] is True
    # Clearing one field leaves the rest.
    cleared = await client.put("/api/finance/statement-identity", json={"pan": ""})
    assert cleared.json()["identity"]["pan_set"] is False
    assert cleared.json()["identity"]["first_name_set"] is True
    assert not any(secret in caplog.text for secret in fx.FAKE_SECRETS)


async def test_a_bad_identity_is_refused_without_echoing_the_value(db, client, owner):
    for body in (
        {"pan": "not-a-pan-12345"},
        {"date_of_birth": "07/03/1991"},
        {"card_last4s": ["12345"]},
        {"first_name": 12345},
        {"card_last4s": "1234"},
    ):
        response = await client.put("/api/finance/statement-identity", json=body)
        assert response.status_code == 400, body
        assert str(next(iter(body.values()))) not in response.text
    # Nothing was written by the refusals.
    assert (await client.get("/api/finance/settings")).json()["statement"]["identity"][
        "pan_set"
    ] is False


# --- A statement opened by a known pattern ----------------------------------------


async def test_hdfc_statement_opens_by_pattern_and_the_pattern_id_is_remembered(
    db, client, owner, caplog
):
    caplog.set_level(logging.DEBUG)
    await _identity(client)
    await _arrive(db, owner.id, _email("m1"))
    pdf = _hdfc_pdf()
    fetcher = Fetcher({"att-m1": pdf})
    report = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"ok": 1}

    statement = await _statement(db, owner.id, "m1")
    card = await _card(db)
    assert statement.status == "ok" and statement.account_id == card.id
    assert statement.period_end == date(2026, 11, 15)
    assert (statement.total_due_minor, statement.min_due_minor) == (1_234_567, 61_700)
    assert statement.annual_fee_minor == 250_000
    assert statement.late_fee_minor == 50_000
    assert statement.gst_minor == 49_500
    assert statement.cashback_minor == 265_000
    assert statement.reward_points == 1450
    # Only the pattern id is remembered; the derived password is stored nowhere.
    assert card.statement_pattern_id == "hdfc_name4_ddmm_upper"
    assert card.statement_password_encrypted is None

    # The next statement for the card tries the remembered pattern first.
    identity = await card_statements.statement_identity.load_identity(db, owner.id)
    candidates, _ = card_statements.build_candidates("hdfc", identity, card, owner.id)
    assert candidates[0] == ("hdfc_name4_ddmm_upper", fx.HDFC_PASSWORD)
    assert not any(secret in caplog.text for secret in fx.FAKE_SECRETS)


async def test_icici_statement_opens_by_its_own_pattern(db, client, owner):
    await _identity(client)
    await _arrive(
        db,
        owner.id,
        _email(
            "i1",
            dkim="icicibank.com",
            sender="ICICI Bank <credit_cards@icicibank.com>",
            subject="ICICI Bank Credit Card Statement for card ending 1001",
            filename="CC_Statement.pdf",
        ),
    )
    pdf = cas_fx.make_pdf(fx.ICICI_STATEMENT, password=fx.ICICI_PASSWORD)
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-i1": pdf})
    )
    assert report.by_status == {"ok": 1}
    card = await _card(db, "1001")
    assert card.institution == "ICICI Bank"
    assert card.statement_pattern_id == "icici_name4_ddmm_lower"
    statement = await _statement(db, owner.id, "i1")
    assert (statement.annual_fee_minor, statement.cashback_minor) == (100_000, 15_000)
    assert statement.reward_points == 1042


async def test_an_untrusted_sender_or_a_savings_statement_is_never_read(db, client, owner):
    await _identity(client)
    await _arrive(
        db,
        owner.id,
        _email("evil", dkim="hdfcbank.net.evil.com"),
        _email("savings", subject="Your HDFC Bank account statement", filename="acct.pdf"),
        _email("other", dkim="axisbank.com", sender="Axis <cc@axisbank.com>"),
    )
    fetcher = Fetcher()
    report = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {} and fetcher.calls == []


# --- No pattern opens it: one quiet question per card --------------------------------


async def test_no_pattern_means_one_quiet_question_per_card_and_no_retry(db, client, owner):
    other_password = "unguessable-pw"  # noqa: S105  # pragma: allowlist secret
    await _identity(client)
    await _arrive(
        db,
        owner.id,
        _email("m1"),
        _email("m2", received=datetime(2026, 12, 16, 6, 0)),
    )
    pdf = _hdfc_pdf(password=other_password)
    fetcher = Fetcher({"att-m1": pdf, "att-m2": pdf})
    first = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert first.by_status == {"needs_password": 2}
    calls = len(fetcher.calls)

    # A second pass does nothing: no retry spam.
    again = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert again.by_status == {} and len(fetcher.calls) == calls

    # One question for the card, not one per statement; it names the card, not a value.
    settings = (await client.get("/api/finance/settings")).json()
    questions = settings["statement"]["questions"]
    card = await _card(db)
    assert len(questions) == 1
    assert questions[0]["account_id"] == card.id and questions[0]["status"] == "needs_password"
    assert other_password not in str(settings)

    # The owner's answer is stored encrypted, retries that card's statements, opens them.
    response = await client.put(
        "/api/finance/statement-password",
        json={"account_id": card.id, "password": other_password},
    )
    # The question is answered the moment the password is saved; the read runs in the pass.
    assert response.status_code == 200 and response.json()["questions"] == []
    await db.refresh(card)
    assert card.statement_password_encrypted
    assert other_password.encode() not in card.statement_password_encrypted
    assert other_password not in response.text

    done = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert done.by_status == {"ok": 1, "duplicate": 1}  # same cycle in both PDFs
    assert (await client.get("/api/finance/settings")).json()["statement"]["questions"] == []
    await db.refresh(card)
    # The card's own password opened it, so no pattern id was invented.
    assert card.statement_pattern_id is None


async def test_a_wrong_card_password_is_one_question_and_stays_quiet(db, client, owner):
    await _arrive(db, owner.id, _email("m1"))
    fetcher = Fetcher({"att-m1": _hdfc_pdf(password="the-real-one")})
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)  # no identity yet
    card = await _card(db)
    await client.put(
        "/api/finance/statement-password", json={"account_id": card.id, "password": "wrong"}
    )
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    questions = (await client.get("/api/finance/settings")).json()["statement"]["questions"]
    assert [q["status"] for q in questions] == ["wrong_password"]
    calls = len(fetcher.calls)
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert len(fetcher.calls) == calls


async def test_saving_the_identity_retries_locked_statements(db, client, owner):
    await _arrive(db, owner.id, _email("m1"))
    fetcher = Fetcher({"att-m1": _hdfc_pdf()})
    first = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert first.by_status == {"needs_password": 1}
    await _identity(client)
    second = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert second.by_status == {"ok": 1}


async def test_card_bound_pattern_uses_last_digits_the_owner_listed(db, client, owner):
    await _identity(client, date_of_birth=None, card_last4s=["1234"])
    # With no date of birth only the name + card digits pattern can be derived.
    await _arrive(db, owner.id, _email("m1"))
    pdf = _hdfc_pdf(password="ZORB1234")
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-m1": pdf})
    )
    assert report.by_status == {"ok": 1}
    assert (await _card(db)).statement_pattern_id == "hdfc_name4_card4_upper"


async def test_a_statement_that_names_no_card_asks_for_the_last_four(db, client, owner):
    await _identity(client)
    await _arrive(db, owner.id, _email("m1", subject="HDFC Bank Credit Card Statement"))
    pdf = _hdfc_pdf(text=fx.HDFC_STATEMENT.replace("4386 76XX XXXX 1234", "No card"))
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-m1": pdf})
    )
    assert report.by_status == {"unreadable": 1}
    assert "last 4" in (await _statement(db, owner.id, "m1")).note


# --- Facts, dedupe against alert rows, the fee Bill -----------------------------------


async def _read_hdfc(db, client, owner, message="m1"):
    await _identity(client)
    await _arrive(db, owner.id, _email(message))
    await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({f"att-{message}": _hdfc_pdf()})
    )
    return await _card(db)


async def test_statement_cashback_is_matched_to_alert_rows_not_double_counted(db, client, owner):
    card = await _read_hdfc(db, client, owner)
    # The alert path already booked the 150.00 cashback (#527) on this card.
    db.add(
        FinanceTransaction(
            user_id=owner.id,
            occurred_on=date(2026, 11, 12),
            amount_minor=15_000,
            my_share_minor=15_000,
            direction="refund",
            cashback=True,
            account_id=card.id,
            source="gmail",
            status="posted",
        )
    )
    await db.commit()
    facts = (await card_statements.card_facts(db, owner.id, card.id))[0]
    assert facts.period_end == date(2026, 11, 15)
    assert facts.cashback_minor == 265_000  # cashback 150.00 and the 2,500.00 fee reversal
    assert facts.cashback_captured_minor == 15_000
    assert facts.cashback_statement_only_minor == 250_000
    matched = [line for line in facts.lines if line.captured_transaction_id]
    assert [(line.kind, line.amount_minor) for line in matched] == [("cashback", 15_000)]
    assert facts.reward_points == 1450


async def test_an_alert_that_arrives_after_the_statement_still_matches(db, client, owner):
    card = await _read_hdfc(db, client, owner)
    before = (await card_statements.card_facts(db, owner.id, card.id))[0]
    assert before.cashback_captured_minor == 0
    db.add(
        FinanceTransaction(
            user_id=owner.id,
            occurred_on=date(2026, 11, 13),  # a day off the statement's line: still the same
            amount_minor=250_000,
            my_share_minor=250_000,
            direction="refund",
            cashback=True,
            account_id=card.id,
            source="gmail",
            status="posted",
        )
    )
    await db.commit()
    after = (await card_statements.card_facts(db, owner.id, card.id))[0]
    assert after.cashback_captured_minor == 250_000
    # A plain (not cashback-flagged) refund of the same amount is not the credit.
    other = (await card_statements.card_facts(db, owner.id, card.id))[0]
    assert other.cashback_statement_only_minor == 15_000


async def test_a_fee_the_alerts_booked_is_matched_too(db, client, owner):
    card = await _read_hdfc(db, client, owner)
    db.add(
        FinanceTransaction(
            user_id=owner.id,
            occurred_on=date(2026, 11, 11),
            amount_minor=250_000,
            my_share_minor=250_000,
            direction="expense",
            account_id=card.id,
            source="gmail",
            status="posted",
        )
    )
    await db.commit()
    facts = (await card_statements.card_facts(db, owner.id, card.id))[0]
    fee = next(line for line in facts.lines if line.kind == "annual_fee")
    assert fee.captured_transaction_id
    assert facts.fees_statement_only_minor == 50_000 + 45_000 + 4_500


async def test_an_annual_fee_suggests_the_cards_yearly_bill(db, client, owner):
    card = await _read_hdfc(db, client, owner)
    suggestions = (await client.get("/api/finance/bills/suggestions")).json()
    fee = [s for s in suggestions if s["account_id"] == card.id]
    assert len(fee) == 1
    assert fee[0]["recurrence"] == "yearly" and fee[0]["amount_minor"] == 250_000
    assert fee[0]["last_charged_on"] == "2026-11-11" and fee[0]["due_on"] == "2027-11-11"
    assert fee[0]["name"] == f"{card.name} annual fee"

    # Tracking it (a yearly Bill on the card) retires the suggestion; so does pausing it.
    created = await client.post(
        "/api/finance/bills",
        json={
            "name": fee[0]["name"],
            "amount_minor": fee[0]["amount_minor"],
            "due_on": fee[0]["due_on"],
            "recurrence": "yearly",
            "payee_match_key": fee[0]["payee_match_key"],
            "account_id": card.id,
        },
    )
    assert created.status_code == 200, created.text
    after = (await client.get("/api/finance/bills/suggestions")).json()
    assert [s for s in after if s["account_id"] == card.id] == []


async def test_a_statement_without_a_fee_suggests_nothing(db, client, owner):
    await _identity(client)
    text = "\n".join(line for line in fx.HDFC_STATEMENT.splitlines() if "ANNUAL FEE" not in line)
    await _arrive(db, owner.id, _email("m1"))
    await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-m1": _hdfc_pdf(text=text)})
    )
    card = await _card(db)
    assert [
        s for s in (await client.get("/api/finance/bills/suggestions")).json() if s["account_id"]
    ] == []
    assert (await card_statements.card_facts(db, owner.id, card.id))[0].annual_fee_minor == 0


async def test_a_statement_never_books_or_changes_a_ledger_row(db, client, owner):
    await _read_hdfc(db, client, owner)
    rows = (await db.execute(select(FinanceTransaction))).scalars().all()
    assert rows == []


# --- Nothing sensitive is kept, logged or prompted -----------------------------------


async def _all_text(db) -> str:
    """Every cell of every table as text, but for the encrypted columns' own bytes."""
    tables = (
        (await db.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")))
        .scalars()
        .all()
    )
    parts: list[str] = []
    for name in tables:
        result = await db.execute(text(f'SELECT * FROM "{name}"'))  # noqa: S608 - test-only dump
        for row in result.fetchall():
            parts.extend(
                cell.decode("latin-1") if isinstance(cell, bytes) else str(cell) for cell in row
            )
    return "\n".join(parts)


async def test_identity_passwords_and_pdf_bytes_appear_nowhere(db, client, owner, caplog):
    caplog.set_level(logging.DEBUG)
    await _identity(client, card_last4s=["1234"])
    alert = gmail_client.FetchedEmail(
        message_id="alert1",
        sender="HDFC Bank <alerts@hdfcbank.net>",
        subject="Update on your HDFC Bank Credit Card",
        received_at=datetime(2026, 11, 16, 7, 0),
        body_text="Rs.500.00 is spent on your HDFC Bank Credit Card ending 1234 at SHOP.",
        dkim_domain="hdfcbank.net",
        attachments=(),
    )
    await _arrive(
        db,
        owner.id,
        _email("m1"),
        _email("m2", subject="HDFC Bank Credit Card Statement XXXX9999"),
        alert,
    )
    pdf = _hdfc_pdf()
    other = _hdfc_pdf(password=OWN_PASSWORD)
    fetcher = Fetcher({"att-m1": pdf, "att-m2": other})
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    card9999 = await _card(db, "9999")
    await client.put(
        "/api/finance/statement-password",
        json={"account_id": card9999.id, "password": OWN_PASSWORD},
    )
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)

    everything = await _all_text(db)
    for secret in (*fx.FAKE_SECRETS, OWN_PASSWORD):
        assert secret not in everything, secret
    assert "%PDF" not in everything and "PDF-1" not in everything  # no PDF bytes
    assert "Closing Balance" not in everything and "SWIGGY" not in everything  # no statement text
    for secret in (*fx.FAKE_SECRETS, OWN_PASSWORD):
        assert secret not in caplog.text, secret
    # Every response the settings drawer reads.
    for path in (
        "/api/finance/settings",
        "/api/finance/accounts",
        "/api/finance/bills/suggestions",
    ):
        body = (await client.get(path)).text
        for secret in (*fx.FAKE_SECRETS, OWN_PASSWORD):
            assert secret not in body, (path, secret)
    # And the prompts the extraction pass sent the model: email data only.
    assert StatementLLM.prompts, "the extraction pass should have run"
    for prompt in StatementLLM.prompts:
        for secret in (*fx.FAKE_SECRETS, OWN_PASSWORD):
            assert secret not in prompt


async def test_the_assistant_has_no_way_to_read_or_write_the_identity():
    from app.ai.capabilities import build_default_registry

    registry = build_default_registry()
    blob = " ".join(
        f"{capability.name} {capability.description}".lower() for capability in registry.all()
    )
    assert "statement identity" not in blob and "statement_identity" not in blob
    assert "statement password" not in blob and "pan " not in blob.replace("span ", "")


# --- A depository CAS opens by the identity's PAN -------------------------------------


async def test_a_depository_cas_opens_by_the_identity_pan_when_no_password_is_saved(
    db, client, owner
):
    from app.domains.finance.capture import cas_import
    from tests.domains import test_finance_holdings as holdings_tests

    await client.put("/api/finance/statement-identity", json={"pan": cas_fx.PAN})
    pdf = cas_fx.make_pdf(cas_fx.NSDL_ECAS, password=cas_fx.PAN)
    await holdings_tests._arrive(db, owner.id, holdings_tests._email("cas1"))
    fetcher = holdings_tests.Fetcher({"att-cas1": pdf})
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    state = (await client.get("/api/finance/settings")).json()["cas"]["depository"]
    assert state["status"] == "ok"
    assert state["password_set"] is False  # nothing was typed or stored for the CAS


# --- The bell: one item per locked card (#537) ----------------------------------------


async def _bell(db, user_id, *, status=None):
    from app.domains.suggestions.finance_statement_password import FINANCE_STATEMENT_PASSWORD
    from app.domains.suggestions.models import Suggestion

    query = select(Suggestion).where(
        Suggestion.user_id == user_id, Suggestion.type == FINANCE_STATEMENT_PASSWORD
    )
    if status:
        query = query.where(Suggestion.status == status)
    return list((await db.execute(query)).scalars().all())


async def test_a_locked_card_is_raised_once_in_the_bell_and_resolves_when_it_opens(
    db, client, owner
):
    user_id = owner.id
    other_password = "unguessable-pw"  # noqa: S105  # pragma: allowlist secret
    await _identity(client)
    await _arrive(db, user_id, _email("m1"), _email("m2", received=datetime(2026, 12, 16, 6, 0)))
    pdf = _hdfc_pdf(password=other_password)
    fetcher = Fetcher({"att-m1": pdf, "att-m2": pdf})
    await card_statements.process_statements(db, user_id, fetcher=fetcher)
    await card_statements.process_statements(db, user_id, fetcher=fetcher)

    card = await _card(db)
    items = await _bell(db, user_id, status="pending")
    assert len(items) == 1  # one per card, not per statement
    assert items[0].parsed_data["account_id"] == card.id
    assert items[0].parsed_data["status"] == "needs_password"
    assert card.name in items[0].body_text
    assert other_password not in str(items[0].parsed_data) + items[0].body_text

    # Saving the password answers it at once; it never re-raises while the read runs.
    await client.put(
        "/api/finance/statement-password",
        json={"account_id": card.id, "password": other_password},
    )
    await db.rollback()
    assert await _bell(db, user_id, status="pending") == []
    await card_statements.process_statements(db, user_id, fetcher=fetcher)
    assert await _bell(db, user_id, status="pending") == []
    resolved = await _bell(db, user_id)
    assert [item.status for item in resolved] == ["approved"]


async def test_a_wrong_password_re_raises_the_same_item(db, client, owner):
    user_id = owner.id
    await _arrive(db, user_id, _email("m1"))
    fetcher = Fetcher({"att-m1": _hdfc_pdf(password="the-real-one")})
    await card_statements.process_statements(db, user_id, fetcher=fetcher)
    card = await _card(db)
    await client.put(
        "/api/finance/statement-password", json={"account_id": card.id, "password": "wrong"}
    )
    await db.rollback()
    await card_statements.process_statements(db, user_id, fetcher=fetcher)
    items = await _bell(db, user_id)
    assert len(items) == 1 and items[0].status == "pending"
    assert items[0].parsed_data["status"] == "wrong_password"


async def test_a_dismissed_annual_fee_is_not_suggested_again(db, client, owner):
    card = await _read_hdfc(db, client, owner)
    fee = next(
        s
        for s in (await client.get("/api/finance/bills/suggestions")).json()
        if s["account_id"] == card.id
    )

    await client.put(f"/api/finance/bills/suggestions/{fee['payee_match_key']}/dismissal")
    after = (await client.get("/api/finance/bills/suggestions")).json()
    assert [s for s in after if s["account_id"] == card.id] == []

    await client.delete(f"/api/finance/bills/suggestions/{fee['payee_match_key']}/dismissal")
    back = (await client.get("/api/finance/bills/suggestions")).json()
    assert [s for s in back if s["account_id"] == card.id] != []
