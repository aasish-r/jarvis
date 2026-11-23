"""Lender loan report email -> the loan account's figures, Gmail and model stubbed (#541).

Each case stores a report email as the sync does, then runs the loan-report pass with
a fetcher that returns an in-test PDF and a fake model that returns a recorded
reading. Assertions are on the queue rows, the loan account, the loans read and the
one quiet password question.
"""

from datetime import date, datetime

import pytest
from sqlalchemy import select, update

from app.core.models import User
from app.domains.finance import service as finance_service
from app.domains.finance.capture import (
    card_statements,
    evidence,
    gmail_client,
    loan_report,
    triage,
)
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.models import (
    FinanceGmailConnection,
    FinanceLoanReport,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.memory.private import set_private
from tests.domains import finance_card_fixtures as card_fx
from tests.domains import finance_cas_fixtures as cas_fx
from tests.domains import finance_loan_fixtures as fx

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
BAJAJ_DOB_PASSWORD = "07031991"  # the fake date of birth, DDMMYYYY  # pragma: allowlist secret

OLD_LAS_TEXT = fx.LAS_TEXT.replace("14/11/2026", "14/10/2026").replace("4,60,000.00", "4,50,000.00")
OLD_LAS_READING = fx.LAS_READING.model_copy(
    update={"as_of": date(2026, 10, 14), "outstanding": "4,50,000.00"}
)


class FakeLLM:
    """Returns the recorded reading whose key appears in the prompt; counts calls."""

    model = "recorded/loan"

    def __init__(self, readings: dict[str, object]):
        self.readings = readings
        self.prompts: list[str] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        self.prompts.append(prompt)
        for key, reading in self.readings.items():
            if key in prompt:
                return reading
        return fx.NOT_A_REPORT


class Fetcher:
    def __init__(self, pdfs: dict[str, bytes]):
        self.pdfs = pdfs
        self.calls: list[str] = []

    def __call__(self, token, message_id, attachment_id, *, part_id=""):
        self.calls.append(attachment_id)
        return self.pdfs[attachment_id]


def _email(
    message_id: str,
    *,
    dkim="bajajfinserv.in",
    sender="Bajaj Finserv <noreply@bajajfinserv.in>",
    subject="Loan Against Securities - Holding Statement 4XXXXXX234760",
    received=datetime(2026, 11, 15, 6, 0),
    filename="LAS_Holding_Statement.pdf",
):
    return gmail_client.FetchedEmail(
        message_id=message_id,
        sender=sender,
        subject=subject,
        received_at=received,
        body_text="Dear customer, please find your statement attached.",
        dkim_domain=dkim,
        attachments=(
            gmail_client.AttachmentMeta(
                attachment_id=f"att-{message_id}",
                filename=filename,
                size=60_000,
                mime="application/pdf",
                part_id="1",
            ),
        ),
    )


def _home(message_id="h1", **kw):
    return _email(
        message_id,
        dkim="hdfcbank.net",
        sender="HDFC Bank <loans@hdfcbank.net>",
        subject="Your Home Loan statement",
        filename="HomeLoan_Statement.pdf",
        **kw,
    )


def _vehicle(message_id="v1", **kw):
    return _email(
        message_id,
        dkim="tatacapital.com",
        sender="Tata Capital <customercare@tatacapital.com>",
        subject="Vehicle Loan statement of account",
        filename="SOA.pdf",
        **kw,
    )


@pytest.fixture(autouse=True)
def _no_background_import(monkeypatch):
    async def inline_only(user_id):
        return None

    monkeypatch.setattr(card_statements, "run_user_import", inline_only)
    monkeypatch.setattr(loan_report, "run_user_import", inline_only)
    # No web research unless a test injects a fake researcher.
    monkeypatch.setattr(loan_report.unlock, "default_researcher", lambda: None)


@pytest.fixture
async def owner(db, client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "loans@example.com", "password": PASSWORD, "name": "Owner"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    client.headers["Authorization"] = f"Bearer {body['token']}"
    user = await db.get(User, body["user"]["id"])
    db.add(
        FinanceGmailConnection(
            user_id=user.id,
            email="owner@example.com",
            refresh_token_encrypted=encrypt_secret("refresh-token"),
            scopes="gmail.readonly",
            status="active",
            backfill_state="done",
        )
    )
    await db.commit()
    return user


async def _arrive(db, user_id, *emails) -> None:
    for email in emails:
        await evidence.store_email(db, user_id, email)
    await db.commit()


async def _report(db, message_id) -> FinanceLoanReport:
    record = (
        await db.execute(
            select(FinanceSourceRecord).where(FinanceSourceRecord.external_message_id == message_id)
        )
    ).scalar_one()
    report = (
        await db.execute(
            select(FinanceLoanReport).where(FinanceLoanReport.source_record_id == record.id)
        )
    ).scalar_one()
    await db.refresh(report)
    return report


async def _loans(db) -> list[FinanceAccount]:
    rows = (
        (await db.execute(select(FinanceAccount).where(FinanceAccount.kind == "loan")))
        .scalars()
        .all()
    )
    for row in rows:
        await db.refresh(row)
    return list(rows)


def _pdf(text: str, password: str | None = None) -> bytes:
    return cas_fx.make_pdf(text, password=password)


async def _run(db, user_id, llm, pdfs):
    fetcher = Fetcher(pdfs)
    result = await loan_report.process_statements(db, user_id, llm=llm, fetcher=fetcher)
    return result, fetcher


# --- Who may queue a report ------------------------------------------------------------


async def test_forged_or_unsigned_mail_never_queues(db, owner):
    await _arrive(
        db,
        owner.id,
        _email("forged", dkim="bajajfinserv.in.evil.com"),
        _email("unsigned", dkim=None),
        _email("lookalike", dkim="evilbajajfinserv.in"),
    )
    assert await loan_report.discover(db, owner.id) == 0
    for dkim in (None, "bajajfinserv.in.evil.com"):
        settled = triage.triage(
            sender="Bajaj Finserv <noreply@bajajfinserv.in>",
            subject="Loan statement",
            dkim_domain=dkim,
            body="Your loan statement is attached.",
            has_pdf=True,
        )
        assert settled is not None and settled.reason == triage.UNTRUSTED_SENDER


async def test_lender_and_bank_signed_reports_queue_and_card_statements_do_not(db, owner):
    card = _email(
        "card",
        dkim="hdfcbank.net",
        sender="HDFC Bank <emailstatements@hdfcbank.net>",
        subject="HDFC Bank Credit Card Statement - EMI summary",
        filename="4386XXXXXXXX1234_Nov2026.pdf",
    )
    no_pdf = _email("nopdf")
    no_pdf = gmail_client.FetchedEmail(**{**no_pdf.__dict__, "attachments": ()})
    await _arrive(db, owner.id, _email("las"), _home(), _vehicle(), card, no_pdf)
    assert await loan_report.discover(db, owner.id) == 3
    assert await loan_report.discover(db, owner.id) == 0  # idempotent
    lenders = {(await _report(db, mid)).lender for mid in ("las", "h1", "v1")}
    assert lenders == {"Bajaj Finserv", "HDFC Bank", "Tata Capital"}

    # The email pass routes the same mail to the statement hook, never to the model.
    for dkim, subject, names in (
        ("bajajfinserv.in", "Loan Against Securities statement", ("LAS.pdf",)),
        ("tatacapital.com", "Statement of account", ("Vehicle_Loan_SOA.pdf",)),
        ("hdfcbank.net", "Your account update", ("HomeLoan.pdf",)),
    ):
        settled = triage.triage(
            sender="x@" + dkim,
            subject=subject,
            dkim_domain=dkim,
            body="Your statement is attached. Outstanding Rs. 1,000.00.",
            has_pdf=True,
            pdf_names=names,
        )
        assert settled is not None and settled.kind == "statement"
    card_triage = triage.triage(
        sender="x@hdfcbank.net",
        subject="Credit Card Statement - EMI summary",
        dkim_domain="hdfcbank.net",
        body="Rs. 1,000.00 spent",
        has_pdf=True,
        pdf_names=("card.pdf",),
    )
    assert card_triage is None or card_triage.reason != triage.LOAN_REPORT


# --- Reading and applying -----------------------------------------------------------------


async def test_a_report_creates_the_loan_keyed_by_lender_and_last_four(db, client, owner):
    await _arrive(db, owner.id, _email("las"))
    llm = FakeLLM({fx.LAS_ACCOUNT: fx.LAS_READING})
    result, _ = await _run(db, owner.id, llm, {"att-las": _pdf(fx.LAS_TEXT)})
    assert result.by_status == {"ok": 1}
    [loan] = await _loans(db)
    assert loan.institution == "Bajaj Finserv" and loan.last4 == "4760"
    assert loan.balance_minor == 46_000_000
    assert loan.balance_as_of == datetime(2026, 11, 14)
    assert loan.discovered is False  # the lender's own report confirms it
    report = await _report(db, "las")
    assert report.status == "ok" and report.account_id == loan.id
    assert report.lender == "Bajaj Finserv" and report.lender_name == "Bajaj Finance Limited"
    assert report.drawing_power_minor == 46_509_900 and report.shortfall_minor == 0
    assert report.dp_to_loan_percent == "101.98"
    assert report.facts_json == [{"label": "Eligible value", "value": "4,65,099.00"}]
    # The prompt held no PAN, email or phone.
    assert fx.LAS_PAN not in llm.prompts[0] and fx.LAS_PHONE not in llm.prompts[0]

    body = (await client.get("/api/finance/loans")).json()
    [entry] = body["loans"] if isinstance(body, dict) else body
    assert entry["outstanding_minor"] == 46_000_000 and entry["low_coverage"] is False


async def test_home_and_vehicle_reports_create_loans_with_no_collateral(db, client, owner):
    await _arrive(db, owner.id, _home(), _vehicle())
    llm = FakeLLM({fx.HOME_ACCOUNT: fx.HOME_READING, fx.VEHICLE_ACCOUNT: fx.VEHICLE_READING})
    result, _ = await _run(
        db, owner.id, llm, {"att-h1": _pdf(fx.HOME_TEXT), "att-v1": _pdf(fx.VEHICLE_TEXT)}
    )
    assert result.by_status == {"ok": 2}
    loans = {loan.institution: loan for loan in await _loans(db)}
    assert loans["HDFC Bank"].last4 == "4588"
    assert loans["HDFC Bank"].balance_minor == 387_241_562
    assert loans["Tata Capital"].last4 == "8812"
    assert loans["Tata Capital"].balance_minor == 31_890_400
    home = await _report(db, "h1")
    assert home.emi_minor == 4_125_600 and home.interest_rate_percent == "8.65"
    assert home.next_due_on == date(2026, 12, 5) and home.loan_kind == "home"
    vehicle = await _report(db, "v1")
    assert vehicle.outstanding_charges_minor == 59_000 and vehicle.loan_kind == "vehicle"
    for report in (home, vehicle):
        assert report.pledged_value_minor is None and report.dp_to_loan_percent is None

    body = (await client.get("/api/finance/loans")).json()
    entries = body["loans"] if isinstance(body, dict) else body
    assert len(entries) == 2
    assert all(entry["low_coverage"] is False for entry in entries)
    assert all(entry["pledged_value_minor"] is None for entry in entries)


async def test_the_newest_report_wins_and_an_older_one_is_superseded(db, owner):
    await _arrive(db, owner.id, _email("new"))
    llm = FakeLLM({"14/11/2026": fx.LAS_READING, "14/10/2026": OLD_LAS_READING})
    await _run(db, owner.id, llm, {"att-new": _pdf(fx.LAS_TEXT)})
    # An older report forwarded later is read, but changes nothing.
    await _arrive(db, owner.id, _email("old", received=datetime(2026, 11, 16, 6, 0)))
    result, _ = await _run(db, owner.id, llm, {"att-old": _pdf(OLD_LAS_TEXT)})
    assert result.by_status == {"superseded": 1}
    assert len(llm.prompts) == 2
    assert (await _report(db, "new")).status == "ok"
    old = await _report(db, "old")
    assert old.status == "superseded" and old.outstanding_minor == 45_000_000
    [loan] = await _loans(db)
    assert loan.balance_minor == 46_000_000

    # A newer report then takes over and supersedes the previous ok.
    newer_text = fx.LAS_TEXT.replace("14/11/2026", "14/12/2026").replace(
        "4,60,000.00", "4,40,000.00"
    )
    newer = fx.LAS_READING.model_copy(
        update={"as_of": date(2026, 12, 14), "outstanding": "4,40,000.00"}
    )
    llm.readings = {"14/12/2026": newer}
    await _arrive(db, owner.id, _email("newer", received=datetime(2026, 12, 15, 6, 0)))
    result, _ = await _run(db, owner.id, llm, {"att-newer": _pdf(newer_text)})
    assert result.by_status == {"ok": 1}
    assert (await _report(db, "new")).status == "superseded"
    [loan] = await _loans(db)
    assert loan.balance_minor == 44_000_000


async def test_an_older_pending_report_is_superseded_without_a_model_call(db, owner):
    await _arrive(
        db,
        owner.id,
        _email("old", received=datetime(2026, 10, 15, 6, 0)),
        _email("new", received=datetime(2026, 11, 15, 6, 0)),
    )
    llm = FakeLLM({"14/11/2026": fx.LAS_READING, "14/10/2026": OLD_LAS_READING})
    result, fetcher = await _run(
        db, owner.id, llm, {"att-new": _pdf(fx.LAS_TEXT), "att-old": _pdf(OLD_LAS_TEXT)}
    )
    assert result.by_status == {"ok": 1, "superseded": 1}
    assert len(llm.prompts) == 1 and fetcher.calls == ["att-new"]
    assert (await _report(db, "old")).status == "superseded"


NO_DIGITS = "Loan Against Securities - Holding Statement"


async def test_a_mail_with_no_digits_is_superseded_only_for_a_lenders_sole_loan(db, owner):
    await _arrive(
        db,
        owner.id,
        _email("old", received=datetime(2026, 10, 15, 6, 0), subject=NO_DIGITS),
        _email("new", received=datetime(2026, 11, 15, 6, 0)),
    )
    llm = FakeLLM({"14/11/2026": fx.LAS_READING, "14/10/2026": OLD_LAS_READING})
    result, fetcher = await _run(
        db, owner.id, llm, {"att-new": _pdf(fx.LAS_TEXT), "att-old": _pdf(OLD_LAS_TEXT)}
    )
    assert result.by_status == {"ok": 1, "superseded": 1}
    assert fetcher.calls == ["att-new"]  # one loan at the lender: the old mail is skipped


async def test_a_mail_with_no_digits_is_read_when_the_lender_has_two_loans(db, owner):
    await finance_service.create_account(
        db,
        owner.id,
        {"name": "Second", "kind": "loan", "institution": "Bajaj Finserv", "last4": "9999"},
    )
    await db.commit()
    await _arrive(
        db,
        owner.id,
        _email("old", received=datetime(2026, 10, 15, 6, 0), subject=NO_DIGITS),
        _email("new", received=datetime(2026, 11, 15, 6, 0)),
    )
    llm = FakeLLM({"14/11/2026": fx.LAS_READING, "14/10/2026": OLD_LAS_READING})
    _, fetcher = await _run(
        db, owner.id, llm, {"att-new": _pdf(fx.LAS_TEXT), "att-old": _pdf(OLD_LAS_TEXT)}
    )
    assert sorted(fetcher.calls) == ["att-new", "att-old"]  # it may be the other loan's


def _transfer(user_id, loan_id, day, amount, **kw):
    return FinanceTransaction(
        user_id=user_id,
        occurred_on=day,
        amount_minor=amount,
        my_share_minor=amount,
        direction="transfer",
        counter_account_id=loan_id,
        source="gmail",
        status=kw.pop("status", "posted"),
        **kw,
    )


def test_balance_after_payments_counts_only_payments_the_report_missed():
    as_of = date(2026, 11, 18)
    paid = [(date(2026, 11, 18), 5), (date(2026, 11, 20), 30), (date(2026, 11, 17), 7)]
    assert loan_report.balance_after_payments(100, as_of, paid) == 70
    assert loan_report.balance_after_payments(20, as_of, paid) == 0  # never below zero
    assert loan_report.balance_after_payments(100, as_of, []) == 100


async def test_a_newer_report_is_reduced_by_payments_booked_after_its_date(db, owner):
    await _arrive(db, owner.id, _email("las"))
    llm = FakeLLM({"14/11/2026": fx.LAS_READING})
    await _run(db, owner.id, llm, {"att-las": _pdf(fx.LAS_TEXT)})
    [loan] = await _loans(db)
    uid, loan_id = owner.id, loan.id
    gone = datetime(2026, 11, 22)
    db.add_all(
        [
            _transfer(uid, loan_id, date(2026, 11, 20), 10_000_000),  # after: counts
            _transfer(uid, loan_id, date(2026, 11, 18), 2_000_000),  # on the day: in the report
            _transfer(uid, loan_id, date(2026, 11, 21), 3_000_000, deleted_at=gone),
            _transfer(uid, loan_id, date(2026, 11, 22), 4_000_000, status="needs_review"),
        ]
    )
    await db.commit()
    text = fx.LAS_TEXT.replace("14/11/2026", "18/11/2026").replace("4,60,000.00", "4,40,000.00")
    reading = fx.LAS_READING.model_copy(
        update={"as_of": date(2026, 11, 18), "outstanding": "4,40,000.00"}
    )
    llm.readings = {"18/11/2026": reading}
    await _arrive(db, owner.id, _email("new18", received=datetime(2026, 11, 23, 6, 0)))
    result, _ = await _run(db, owner.id, llm, {"att-new18": _pdf(text)})
    assert result.by_status == {"ok": 1}
    [loan] = await _loans(db)
    assert loan.balance_minor == 44_000_000 - 10_000_000
    assert loan.balance_as_of == datetime(2026, 11, 18)


async def test_a_mail_that_is_not_a_report_is_never_read_again(db, owner):
    await _arrive(db, owner.id, _email("promo", subject="Get a personal loan in minutes"))
    llm = FakeLLM({})
    result, _ = await _run(db, owner.id, llm, {"att-promo": _pdf("Special offer!")})
    assert result.by_status == {"not_report": 1}
    again, fetcher = await _run(db, owner.id, llm, {"att-promo": _pdf("Special offer!")})
    assert again.by_status == {} and fetcher.calls == []
    assert len(llm.prompts) == 1
    assert await _loans(db) == []


async def test_a_report_with_no_outstanding_is_unreadable(db, owner):
    await _arrive(db, owner.id, _email("las"))
    reading = fx.LAS_READING.model_copy(update={"outstanding": "9,99,999.00"})
    llm = FakeLLM({fx.LAS_ACCOUNT: reading})
    result, _ = await _run(db, owner.id, llm, {"att-las": _pdf(fx.LAS_TEXT)})
    assert result.by_status == {"unreadable": 1}
    report = await _report(db, "las")
    assert report.note == "no outstanding stated" and report.account_id is None


# --- Locked reports --------------------------------------------------------------------------


async def _identity(db, user_id):
    for name, value in (
        ("first_name", card_fx.FAKE_FIRST),
        ("last_name", card_fx.FAKE_LAST),
        ("date_of_birth", card_fx.FAKE_DOB_ISO),
        ("pan", card_fx.FAKE_PAN),
    ):
        await set_private(db, user_id, name, None, value)
    await db.commit()


async def _own_password(db, user_id, loan, password):
    """The loan's own typed password, saved as its private fact; its reports retry."""
    await set_private(db, user_id, "statement_password", loan.id, password)
    await db.execute(
        update(FinanceLoanReport)
        .where(
            FinanceLoanReport.account_id == loan.id,
            FinanceLoanReport.status.in_(("needs_password", "wrong_password")),
        )
        .values(status="pending")
    )
    await db.commit()


async def test_a_pdf_locked_with_a_derived_password_opens(db, client, owner):
    await _identity(db, owner.id)
    await _arrive(db, owner.id, _email("las"))
    llm = FakeLLM({fx.LAS_ACCOUNT: fx.LAS_READING})
    result, _ = await _run(
        db, owner.id, llm, {"att-las": _pdf(fx.LAS_TEXT, password=BAJAJ_DOB_PASSWORD)}
    )
    assert result.by_status == {"ok": 1}
    [loan] = await _loans(db)
    assert loan.statement_pattern_id == "bajaj_dob_ddmmyyyy"
    assert BAJAJ_DOB_PASSWORD not in llm.prompts[0]


async def test_a_pdf_nothing_opens_asks_once_for_that_loan(db, client, owner):
    unguessable = "zz-unguessable-9"  # noqa: S105  # pragma: allowlist secret
    await _identity(db, owner.id)
    # Every fact a Bajaj or common format needs is saved: no fact is left to ask for.
    await set_private(db, owner.id, "mobile", None, "9876543210")
    await db.commit()
    await _arrive(
        db,
        owner.id,
        _email("las1", received=datetime(2026, 10, 15, 6, 0)),
        _email("las2"),
    )
    pdf = _pdf(fx.LAS_TEXT, password=unguessable)
    llm = FakeLLM({fx.LAS_ACCOUNT: fx.LAS_READING})
    result, _ = await _run(db, owner.id, llm, {"att-las1": pdf, "att-las2": pdf})
    assert result.by_status == {"needs_password": 2}
    assert llm.prompts == []

    [loan] = await _loans(db)
    assert loan.institution == "Bajaj Finserv" and loan.last4 == "4760"  # from the subject
    questions = await card_statements.questions(db, owner.id)
    assert [(q.account_id, q.kind, q.status) for q in questions] == [
        (loan.id, "loan", "needs_password")
    ]
    # Every format was built with the saved facts and failed: both wait on the password.
    for message in ("las1", "las2"):
        waiting = (await _report(db, message)).waiting_on
        assert waiting["need"] == "password" and waiting["account_id"] == loan.id
        assert waiting["tried"][0]["format_id"] == "bajaj_dob_ddmmyyyy"
        assert waiting["tried"][0]["fields_used"] == ["date_of_birth"]
        assert unguessable not in str(waiting)

    # No retry spam.
    again, fetcher = await _run(db, owner.id, llm, {"att-las1": pdf, "att-las2": pdf})
    assert again.by_status == {} and fetcher.calls == []

    # A wrong typed password is the same one question, now wrong_password.
    await _own_password(db, owner.id, loan, "nope")
    wrong, _ = await _run(db, owner.id, llm, {"att-las1": pdf, "att-las2": pdf})
    assert wrong.by_status == {"wrong_password": 2}
    [question] = await card_statements.questions(db, owner.id)
    assert question.status == "wrong_password"

    # The right password retries that loan's reports and opens them.
    await _own_password(db, owner.id, loan, unguessable)
    done, _ = await _run(db, owner.id, llm, {"att-las1": pdf, "att-las2": pdf})
    assert done.by_status.get("ok") == 1
    assert await card_statements.questions(db, owner.id) == []
    await db.refresh(loan)
    assert loan.balance_minor == 46_000_000
    assert loan.statement_pattern_id is None  # the owner's own password opened it
