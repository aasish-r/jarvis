"""Card statement email -> facts on the card, end to end with Gmail stubbed (#528).

Each case stores a statement email as the sync does, lets the extraction pass read it
(recorded model answer), then runs the card-statement pass with a fetcher that returns
an in-test encrypted PDF. Assertions are on what the REST surface and the database
show: the facts, the quiet per-card question, the suggested fee Bill, and above all that
the owner's private facts, passwords and PDF bytes appear nowhere they must not.

Since #543 passwords are built from private facts in Memory (``memory.private``) by the
statement unlock resolver (``unlock``); these tests save the facts there directly. An
opened statement is read by one model call (``card_reader``), faked here by
``fx.FakeCardLLM`` with recorded readings, and grounded by code.
"""

import logging
from datetime import date, datetime

import pytest
from sqlalchemy import select, text, update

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
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.memory.private import private_state, set_private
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
def card_llm(monkeypatch):
    """The card reader's model for every pass in this module (recorded readings)."""
    llm = fx.FakeCardLLM()
    monkeypatch.setattr(card_statements, "get_llm_client", lambda *args, **kwargs: llm)
    return llm


@pytest.fixture(autouse=True)
def _no_background_import(monkeypatch):
    async def inline_only(user_id):
        return None

    monkeypatch.setattr(card_statements, "run_user_import", inline_only)
    # No web research unless a test injects a fake researcher.
    monkeypatch.setattr(card_statements.unlock, "default_researcher", lambda: None)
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


async def _identity(db, user_id, **fields):
    """Save the owner's private facts (``None`` leaves one unsaved)."""
    values = {
        "first_name": fx.FAKE_FIRST,
        "last_name": fx.FAKE_LAST,
        "date_of_birth": fx.FAKE_DOB_ISO,
        "pan": fx.FAKE_PAN,
        **fields,
    }
    for name, value in values.items():
        if value is not None:
            await set_private(db, user_id, name, None, value)
    await db.commit()


async def _own_password(db, user_id, account, password):
    """The card's own typed password, saved as its private fact; its statements retry."""
    from app.domains.finance import statement_bell

    await set_private(db, user_id, "statement_password", account.id, password)
    await db.execute(
        update(FinanceCardStatement)
        .where(
            FinanceCardStatement.account_id == account.id,
            FinanceCardStatement.status.in_(("needs_password", "wrong_password")),
        )
        .values(status="pending", waiting_on=None)
    )
    await statement_bell.sync_statement_password_bell(db, user_id)
    await db.commit()


async def _questions(db, user_id) -> list[dict]:
    """The cards whose newest statement is locked: account and status, never a value."""
    return [
        {"account_id": q.account_id, "status": q.status}
        for q in await card_statements.questions(db, user_id)
    ]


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


# --- A statement opened by a known pattern ----------------------------------------


async def test_hdfc_statement_opens_by_pattern_and_the_pattern_id_is_remembered(
    db, client, owner, caplog
):
    caplog.set_level(logging.DEBUG)
    await _identity(db, owner.id)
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

    assert statement.waiting_on is None
    assert not any(secret in caplog.text for secret in fx.FAKE_SECRETS)


async def test_icici_statement_opens_by_its_own_pattern(db, client, owner):
    await _identity(db, owner.id)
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
    await _identity(db, owner.id)
    await _arrive(
        db,
        owner.id,
        _email("evil", dkim="hdfcbank.net.evil.com"),
        _email("savings", subject="Your HDFC Bank account statement", filename="acct.pdf"),
        _email("other", dkim="cards.example.com", sender="Cards <cc@cards.example.com>"),
        _email("lender", dkim="bajajfinserv.in", sender="Bajaj <noreply@bajajfinserv.in>"),
    )
    fetcher = Fetcher()
    report = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {} and fetcher.calls == []


# --- No pattern opens it: one quiet question per card --------------------------------


async def test_no_pattern_means_one_quiet_question_per_card_and_no_retry(db, client, owner):
    other_password = "unguessable-pw"  # noqa: S105  # pragma: allowlist secret
    await _identity(db, owner.id)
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
    questions = await _questions(db, owner.id)
    card = await _card(db)
    assert len(questions) == 1
    assert questions[0]["account_id"] == card.id and questions[0]["status"] == "needs_password"
    assert other_password not in str(questions)
    # Every format was built and failed: each statement waits on the password, naming
    # the formats it tried (labels only).
    statement = await _statement(db, owner.id, "m1")
    assert statement.waiting_on["need"] == "password"
    assert statement.waiting_on["account_id"] == card.id
    tried = [item["format_id"] for item in statement.waiting_on["tried"]]
    assert tried[:2] == ["hdfc_name4_ddmm_upper", "hdfc_name4_card4_upper"]
    assert other_password not in str(statement.waiting_on)

    # The owner's answer is kept as the card's private password; its statements open.
    await _own_password(db, owner.id, card, other_password)
    assert await _questions(db, owner.id) == []
    done = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert done.by_status == {"ok": 1, "duplicate": 1}  # same cycle in both PDFs
    assert await _questions(db, owner.id) == []
    await db.refresh(card)
    # The card's own password opened it, so no format id was invented.
    assert card.statement_pattern_id is None


async def test_a_wrong_card_password_is_one_question_and_stays_quiet(db, client, owner):
    await _arrive(db, owner.id, _email("m1"))
    fetcher = Fetcher({"att-m1": _hdfc_pdf(password="the-real-one")})
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)  # no facts yet
    card = await _card(db)
    await _own_password(db, owner.id, card, "wrong")
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert [q["status"] for q in await _questions(db, owner.id)] == ["wrong_password"]
    calls = len(fetcher.calls)
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert len(fetcher.calls) == calls


async def test_saved_facts_open_a_requeued_statement(db, client, owner):
    await _arrive(db, owner.id, _email("m1"))
    fetcher = Fetcher({"att-m1": _hdfc_pdf()})
    first = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert first.by_status == {"needs_password": 1}
    # With no facts at all, the first format short of a single fact names that fact.
    statement = await _statement(db, owner.id, "m1")
    assert statement.waiting_on == {"need": "fact", "field": "first_name", "scope": None}
    await _identity(db, owner.id)
    await db.execute(update(FinanceCardStatement).values(status="pending"))
    await db.commit()
    second = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert second.by_status == {"ok": 1}


async def test_card_bound_pattern_uses_the_cards_last_digits(db, client, owner):
    await _identity(db, owner.id, date_of_birth=None)
    # With no date of birth only the name + card digits pattern can be built; the
    # digits are the card's own (from the mail), not a saved fact.
    await _arrive(db, owner.id, _email("m1"))
    pdf = _hdfc_pdf(password="ZORB1234")
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-m1": pdf})
    )
    assert report.by_status == {"ok": 1}
    assert (await _card(db)).statement_pattern_id == "hdfc_name4_card4_upper"


async def test_a_statement_that_names_no_card_asks_for_the_last_four(db, client, owner):
    await _identity(db, owner.id)
    await _arrive(
        db,
        owner.id,
        _email("m1", subject="HDFC Bank Credit Card Statement", filename="Statement_Nov2026.pdf"),
    )
    pdf = _hdfc_pdf(text=fx.HDFC_STATEMENT.replace("4386 76XX XXXX 1234", "No card"))
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-m1": pdf})
    )
    assert report.by_status == {"unreadable": 1}
    assert "last 4" in (await _statement(db, owner.id, "m1")).note


async def test_hdfcs_two_digit_filename_finds_the_one_card_ending_in_them(db, client, owner):
    """Tracker #2: HDFC's filename shows only the card's last two digits.

    The only live HDFC card ending in them is the statement's card, so a statement that
    stays locked waits on that card's password and the bell can ask for it.
    """
    from app.domains.finance import statement_bell

    for last4 in ("9649", "0789"):
        db.add(
            FinanceAccount(
                user_id=owner.id,
                name="HDFC Bank Credit Card",
                kind="credit_card",
                institution="HDFC Bank",
                last4=last4,
            )
        )
    await db.commit()
    await _identity(db, owner.id)
    regalia = _email(
        "m1",
        subject="Your HDFC Bank - Regalia Gold Credit Card Statement - November-2026",
        filename="5522XXXXXXXXXX49_12-11-2026_187.pdf",
    )
    await _arrive(db, owner.id, regalia)
    fetcher = Fetcher({"att-m1": _hdfc_pdf(password="unguessable-pw")})
    report = await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert report.by_status == {"needs_password": 1}

    statement = await _statement(db, owner.id, "m1")
    card = await _card(db, "9649")
    assert statement.account_id == card.id
    assert statement.waiting_on["need"] == "password"
    assert statement.waiting_on["account_id"] == card.id
    # The card's digits were known, so the formats built on them were tried too.
    tried = [item["format_id"] for item in statement.waiting_on["tried"]]
    assert "hdfc_name4_card4_upper" in tried
    waiting = await statement_bell.waiting_statements(db, owner.id)
    assert [w.account_id for w in waiting] == [card.id]


async def test_two_digits_shared_by_two_cards_attach_to_neither(db, client, owner):
    for last4 in ("9649", "1149"):
        db.add(
            FinanceAccount(
                user_id=owner.id,
                name="HDFC Bank Credit Card",
                kind="credit_card",
                institution="HDFC Bank",
                last4=last4,
            )
        )
    await db.commit()
    await _arrive(
        db,
        owner.id,
        _email("m1", subject="HDFC Bank Credit Card Statement", filename="5522XXXXXXXXXX49.pdf"),
    )
    await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-m1": _hdfc_pdf(password="unguessable-pw")})
    )
    assert (await _statement(db, owner.id, "m1")).account_id is None


async def test_a_statement_locked_before_543_with_no_card_opens_once_requeued(db, client, owner):
    """Tracker #2: 80 such rows sat locked in production, out of every bell and retry.

    The migration ``2026_12_04_requeue_pre543_card_statements`` puts them back to
    ``pending``; the pass then opens each with the saved facts and finds its card in
    the PDF.
    """
    from app.domains.finance import statement_bell

    owner_id = owner.id

    await _arrive(db, owner_id, _email("m1"))
    fetcher = Fetcher({"att-m1": _hdfc_pdf()})
    await card_statements.process_statements(db, owner_id, fetcher=fetcher)  # no facts yet
    statement_id = (await _statement(db, owner_id, "m1")).id
    # The shape a pre-#543 pass left: locked, no card attached (the mail's digits were
    # not read then), nothing recorded to wait on.
    await db.execute(
        text(
            "UPDATE finance_card_statements SET status = 'needs_password', account_id = NULL, "
            "waiting_on = NULL, "
            "note = 'Encrypted: add this card''s password in Money settings.' WHERE id = :id"
        ),
        {"id": statement_id},
    )
    await db.commit()
    db.expire_all()
    await _identity(db, owner_id)
    calls = len(fetcher.calls)

    # Stuck: no pass reads it and no bell item asks about it.
    stuck = await card_statements.process_statements(db, owner_id, fetcher=fetcher)
    assert stuck.by_status == {} and len(fetcher.calls) == calls
    assert await statement_bell.waiting_statements(db, owner_id) == []

    # What the migration does.
    await db.execute(
        text("UPDATE finance_card_statements SET status = 'pending', note = NULL WHERE id = :id"),
        {"id": statement_id},
    )
    await db.commit()
    db.expire_all()
    report = await card_statements.process_statements(db, owner_id, fetcher=fetcher)
    assert report.by_status == {"ok": 1}
    statement = await db.get(FinanceCardStatement, statement_id)
    card = await _card(db)
    assert statement.account_id == card.id
    assert statement.total_due_minor == 1_234_567


# --- Facts, dedupe against alert rows, the fee Bill -----------------------------------


async def _read_hdfc(db, client, owner, message="m1"):
    await _identity(db, owner.id)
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
    await _identity(db, owner.id)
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


async def test_identity_passwords_and_pdf_bytes_appear_nowhere(db, client, owner, caplog, card_llm):
    caplog.set_level(logging.DEBUG)
    await _identity(db, owner.id)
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
    await _own_password(db, owner.id, card9999, OWN_PASSWORD)
    await card_statements.process_statements(db, owner.id, fetcher=fetcher)
    assert (await _statement(db, owner.id, "m2")).status == "ok"

    everything = await _all_text(db)
    for secret in (*fx.FAKE_SECRETS, OWN_PASSWORD):
        assert secret not in everything, secret
    # The model read both statements and saw no private fact, password or card number.
    assert len(card_llm.prompts) == 2
    for prompt in card_llm.prompts:
        for secret in (*fx.FAKE_SECRETS, OWN_PASSWORD, "4386 76XX XXXX 1234"):
            assert secret not in prompt, secret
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


# --- A depository CAS opens by the saved PAN ---------------------------------------------


async def test_a_depository_cas_opens_by_the_saved_pan_when_no_password_is_saved(db, client, owner):
    from app.domains.finance.capture import cas_import
    from tests.domains import test_finance_holdings as holdings_tests

    await set_private(db, owner.id, "pan", None, cas_fx.PAN)
    await db.commit()
    pdf = cas_fx.make_pdf(cas_fx.NSDL_ECAS, password=cas_fx.PAN)
    await holdings_tests._arrive(db, owner.id, holdings_tests._email("cas1"))
    fetcher = holdings_tests.Fetcher({"att-cas1": pdf})
    await cas_import.process_statements(db, owner.id, fetcher=fetcher)
    assert (await holdings_tests._cas(db, owner.id))["status"] == "ok"
    # Nothing was typed or stored for the CAS: the PAN fact alone opened it.
    assert not [f for f in await private_state(db, owner.id) if f.field == "statement_password"]


# --- The bell mirrors what a locked card waits on (#537, #543) ------------------------


@pytest.fixture
def bell_syncs(monkeypatch):
    """Record every bell sync the pass asks for (the bell's own items are T6's)."""
    from app.domains.finance import statement_bell

    calls: list[str] = []

    async def record(db, user_id):
        calls.append(user_id)
        return False

    monkeypatch.setattr(statement_bell, "sync_statement_password_bell", record)
    return calls


async def test_a_locked_card_waits_once_and_clears_when_it_opens(db, client, owner, bell_syncs):
    user_id = owner.id
    other_password = "unguessable-pw"  # noqa: S105  # pragma: allowlist secret
    await _identity(db, owner.id)
    await _arrive(db, user_id, _email("m1"), _email("m2", received=datetime(2026, 12, 16, 6, 0)))
    pdf = _hdfc_pdf(password=other_password)
    fetcher = Fetcher({"att-m1": pdf, "att-m2": pdf})
    await card_statements.process_statements(db, user_id, fetcher=fetcher)
    assert bell_syncs == [user_id, user_id]  # once per statement written
    await card_statements.process_statements(db, user_id, fetcher=fetcher)

    card = await _card(db)
    questions = await card_statements.questions(db, user_id)
    assert [(q.account_id, q.status) for q in questions] == [(card.id, "needs_password")]
    waits = [(await _statement(db, user_id, m)).waiting_on for m in ("m1", "m2")]
    assert {w["need"] for w in waits} == {"password"}
    assert other_password not in str(waits)

    await _own_password(db, user_id, card, other_password)
    await card_statements.process_statements(db, user_id, fetcher=fetcher)
    assert await card_statements.questions(db, user_id) == []
    for message in ("m1", "m2"):
        assert (await _statement(db, user_id, message)).waiting_on is None


async def test_a_wrong_password_is_still_one_question(db, client, owner, bell_syncs):
    user_id = owner.id
    await _arrive(db, user_id, _email("m1"))
    fetcher = Fetcher({"att-m1": _hdfc_pdf(password="the-real-one")})
    await card_statements.process_statements(db, user_id, fetcher=fetcher)
    card = await _card(db)
    await _own_password(db, user_id, card, "wrong")
    await card_statements.process_statements(db, user_id, fetcher=fetcher)
    [question] = await card_statements.questions(db, user_id)
    assert question.status == "wrong_password"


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


# --- Any trusted bank, one model reader (#543 AC17) -----------------------------------


class _Researcher:
    """The format researcher, recorded: finds the bank's format on the web once."""

    def __init__(self, *found: tuple[str, ...]):
        from app.domains.finance.capture.unlock_contract import ResearchedRecipe

        self.found = [
            ResearchedRecipe(tokens=tokens, source_url="https://bank.example/pw", quote="format")
            for tokens in found
        ]
        self.calls: list[tuple] = []

    async def research(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return list(self.found)


def _axis_email(message_id="a1"):
    return _email(
        message_id,
        dkim="axisbank.com",
        sender="Axis Bank <cc.statements@axisbank.com>",
        subject="Your Axis Bank Credit Card Statement for card ending 7788",
        filename="Credit_Card_Statement.pdf",
        received=datetime(2026, 11, 19, 6, 0),
    )


async def test_any_trusted_banks_card_statement_is_queued_opened_and_read(
    db, client, owner, card_llm
):
    await _identity(db, owner.id)
    await _arrive(db, owner.id, _axis_email())
    assert await card_statements.discover(db, owner.id) == 1  # queued: a trusted bank
    statement = await _statement(db, owner.id, "a1")
    assert (statement.status, statement.issuer) == ("pending", "Axis Bank")
    await db.commit()

    researcher = _Researcher(("NAME4_UPPER", "DDMM"))
    pdf = cas_fx.make_pdf(fx.AXIS_STATEMENT, password=fx.AXIS_PASSWORD)
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-a1": pdf}), researcher=researcher
    )
    assert report.by_status == {"ok": 1}
    assert researcher.calls == [(("Axis Bank", "card"), {})]  # no seed: looked up once
    assert len(card_llm.prompts) == 1  # one model read

    card = await _card(db, "7788")
    assert card.institution == "Axis Bank"
    statement = await _statement(db, owner.id, "a1")
    assert statement.account_id == card.id
    assert (statement.period_start, statement.period_end) == (
        date(2026, 10, 19),
        date(2026, 11, 18),
    )
    assert statement.due_on == date(2026, 12, 8)
    assert (statement.total_due_minor, statement.min_due_minor) == (2_345_678, 118_000)
    assert (statement.annual_fee_minor, statement.gst_minor) == (50_000, 9_000)
    assert (statement.late_fee_minor, statement.cashback_minor) == (0, 34_990)
    assert statement.reward_points == 3210
    # The Bill value ledger and fee suggestions read it like any other card's.
    [facts] = await card_statements.card_facts(db, owner.id, card.id)
    assert facts.cashback_statement_only_minor == 34_990
    assert facts.fees_statement_only_minor == 59_000
    [suggestion] = await card_statements.fee_suggestions(db, owner.id)
    assert (suggestion.account_id, suggestion.amount_minor) == (card.id, 50_000)
    assert suggestion.charged_on == date(2026, 11, 2)


async def test_a_figure_the_statement_does_not_print_is_dropped(db, client, owner, card_llm):
    invented = {
        **fx.AXIS_READING,
        "min_due": "1,500.00",  # not printed
        "reward_points": "9,999",  # not printed
        "lines": [
            *fx.AXIS_READING["lines"],
            {"kind": "late_fee", "on": "2026-11-06", "description": "LATE FEE", "amount": "750.00"},
            # The offer line and the payment are not cashback, whatever the model says.
            {"kind": "cashback", "description": "Earn 10% cashback on dining", "amount": "250.00"},
            {"kind": "cashback", "description": "BBPS PAYMENT RECEIVED", "amount": "10,000.00"},
            # A debit is never cashback.
            {"kind": "cashback", "description": "FLIPKART INTERNET", "amount": "3,499.00"},
        ],
    }
    card_llm.readings = {"Statement Generation Date": invented}
    await _identity(db, owner.id)
    await _arrive(db, owner.id, _axis_email())
    pdf = cas_fx.make_pdf(fx.AXIS_STATEMENT, password=None)
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-a1": pdf}), researcher=None
    )
    assert report.by_status == {"ok": 1}
    statement = await _statement(db, owner.id, "a1")
    assert statement.total_due_minor == 2_345_678
    assert statement.min_due_minor is None and statement.reward_points is None
    assert (statement.late_fee_minor, statement.cashback_minor) == (0, 34_990)


async def test_a_pdf_the_model_says_is_no_statement_is_not_statement(db, client, owner, card_llm):
    card_llm.readings = {}
    await _identity(db, owner.id)
    await _arrive(db, owner.id, _axis_email())
    pdf = cas_fx.make_pdf(fx.AXIS_STATEMENT, password=None)
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-a1": pdf}), researcher=None
    )
    assert report.by_status == {"not_statement": 1}
    assert (await _statement(db, owner.id, "a1")).total_due_minor is None


async def test_a_model_failure_costs_one_attempt_and_three_fail_it(db, client, owner, card_llm):
    class Broken:
        model = "recorded/broken"
        calls = 0

        async def complete(self, *args, **kwargs):
            Broken.calls += 1
            raise RuntimeError("provider down")

    await _identity(db, owner.id)
    await _arrive(db, owner.id, _axis_email())
    pdf = cas_fx.make_pdf(fx.AXIS_STATEMENT, password=None)
    for _ in range(card_statements.MAX_ATTEMPTS + 1):
        await card_statements.process_statements(
            db, owner.id, llm=Broken(), fetcher=Fetcher({"att-a1": pdf}), researcher=None
        )
    statement = await _statement(db, owner.id, "a1")
    assert statement.status == "failed" and statement.attempts == card_statements.MAX_ATTEMPTS
    assert Broken.calls == card_statements.MAX_ATTEMPTS


# --- W2fix: every attachment is tried; a model failure keeps the unlock ----------------

MITC_TEXT = """\
Axis Bank Credit Cards
Most Important Terms and Conditions
Fees and charges apply as per the schedule. Late payment fee up to 1,300.00.
"""


def _two_pdf_email(message_id="a1"):
    email = _axis_email(message_id)
    leaflet = gmail_client.AttachmentMeta(
        attachment_id=f"mitc-{message_id}",
        filename="MITC.pdf",
        size=40_000,
        mime="application/pdf",
        part_id="2",
    )
    return gmail_client.FetchedEmail(
        message_id=email.message_id,
        sender=email.sender,
        subject=email.subject,
        received_at=email.received_at,
        body_text=email.body_text,
        dkim_domain=email.dkim_domain,
        attachments=(leaflet, *email.attachments),
    )


async def test_an_unlocked_leaflet_before_a_locked_statement_still_asks(
    db, client, owner, card_llm
):
    await _identity(db, owner.id, date_of_birth=None)
    await _arrive(db, owner.id, _two_pdf_email())
    fetcher = Fetcher(
        {
            "mitc-a1": cas_fx.make_pdf(MITC_TEXT, password=None),
            "att-a1": cas_fx.make_pdf(fx.AXIS_STATEMENT, password=fx.AXIS_PASSWORD),
        }
    )
    report = await card_statements.process_statements(
        db, owner.id, fetcher=fetcher, researcher=None
    )
    assert fetcher.calls == ["mitc-a1", "att-a1"]  # the leaflet did not end the search
    assert report.by_status == {"needs_password": 1}
    assert (await _statement(db, owner.id, "a1")).status == "needs_password"


async def test_an_unlocked_leaflet_before_the_statement_still_reads_it(db, client, owner, card_llm):
    await _identity(db, owner.id)
    await _arrive(db, owner.id, _two_pdf_email())
    fetcher = Fetcher(
        {
            "mitc-a1": cas_fx.make_pdf(MITC_TEXT, password=None),
            "att-a1": cas_fx.make_pdf(fx.AXIS_STATEMENT, password=None),
        }
    )
    report = await card_statements.process_statements(
        db, owner.id, fetcher=fetcher, researcher=None
    )
    assert report.by_status == {"ok": 1}
    assert len(card_llm.prompts) == 2  # the leaflet and the statement, one read each
    assert (await _statement(db, owner.id, "a1")).total_due_minor == 2_345_678


async def test_a_model_failure_after_opening_keeps_the_format_that_opened_it(
    db, client, owner, card_llm
):
    from app.domains.finance.capture.models import StatementFormat

    class Broken:
        model = "recorded/broken"

        async def complete(self, *args, **kwargs):
            raise RuntimeError("provider down")

    await _identity(db, owner.id)
    await _arrive(db, owner.id, _axis_email())
    pdf = cas_fx.make_pdf(fx.AXIS_STATEMENT, password=fx.AXIS_PASSWORD)
    researcher = _Researcher(("NAME4_UPPER", "DDMM"))
    report = await card_statements.process_statements(
        db, owner.id, llm=Broken(), fetcher=Fetcher({"att-a1": pdf}), researcher=researcher
    )
    assert report.by_status == {"retry": 1}
    statement = await _statement(db, owner.id, "a1")
    assert (statement.status, statement.attempts) == ("pending", 1)
    verified = (
        (
            await db.execute(
                select(StatementFormat).where(
                    StatementFormat.issuer == "Axis Bank",
                    StatementFormat.kind == "card",
                    StatementFormat.status == "verified",
                )
            )
        )
        .scalars()
        .all()
    )
    assert [row.recipe for row in verified] == [["NAME4_UPPER", "DDMM"]]

    # The next pass opens it with the kept format: no second web lookup.
    again = _Researcher()
    report = await card_statements.process_statements(
        db, owner.id, fetcher=Fetcher({"att-a1": pdf}), researcher=again
    )
    assert report.by_status == {"ok": 1} and again.calls == []


async def test_an_answer_reads_only_its_own_statements_inline_capped(
    db, client, owner, monkeypatch
):
    from app.domains.finance import unlock_answers

    seen: list[dict] = []

    async def fake(db, user_id, **kwargs):
        seen.append(kwargs)
        return card_statements.CardReport()

    monkeypatch.setattr(card_statements, "process_statements", fake)
    assert await unlock_answers.run_pass(db, owner.id, frozenset({"card"}), card_ids=["s1", "s2"])
    assert seen == [
        {
            "researcher": None,
            "only": frozenset({"s1", "s2"}),
            "limit": unlock_answers.INLINE_CARD_READS,
        }
    ]
    assert unlock_answers.INLINE_CARD_READS == 2
