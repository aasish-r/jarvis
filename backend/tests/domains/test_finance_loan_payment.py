"""A payment to the owner's loan is money Moved, never spending (#541 T3, T11).

The rule names no lender: a loan is found by its digits next to "loan"/"EMI", or, for a
non-bank lender, by the name on the loan account or its newest report.

SYNTHETIC: the alert is modelled on a real HDFC UPI debit to Bajaj Finance; digits and
references are fakes. Each case stores the mail as the Gmail sync does and runs the
extraction pass with the model stubbed by a recorded answer.
"""

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.domains.finance import service as finance_service
from app.domains.finance.capture import own_money, processor
from app.domains.finance.capture.models import (
    FinanceImportCursor,
    FinanceLoanReport,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceAccount
from tests.domains import finance_email_corpus as corpus
from tests.domains import test_finance_own_money as own
from tests.domains.test_finance_email_pipeline import _rows, _store

OUTSTANDING = 40_000_000  # ₹4,00,000.00
PAYMENT = 10_000_000  # ₹1,00,000.00


def _bajaj(id: str, received: datetime, *, ref: str) -> corpus.Email:
    return own._hdfc(
        id,
        f"Debit alert: UPI to Bajaj Finance Limited ({id})",
        "HDFC Bank UPI debit alert: Rs.100000.00 is debited from your account ending 9556 "
        "towards VPA bajajfinservlr.ccav＠hdfcbank (Bajaj Finance Limited) on "
        f"{received:%d-%m-%y}. UPI transaction reference no.: {ref}.",
        received,
        kind="upi_alert",
        amount="Rs.100000.00",
        counterparty="Bajaj Finance Limited",
        merchant="Bajaj Finance Limited",
        occurred_on=f"{received:%Y-%m-%d}",
        reference_id=ref,
        title="UPI to Bajaj Finance",
        tags=["loan"],
    )


PAYMENT_MAIL = _bajaj("hdfc-bajaj-pay-1", datetime(2026, 11, 10, 5, 0), ref="664024751936")
SECOND_MAIL = _bajaj("hdfc-bajaj-pay-2", datetime(2026, 11, 12, 5, 0), ref="664024751937")
EMAILS = (PAYMENT_MAIL, SECOND_MAIL)


@pytest.fixture
async def owner(db, sample_user):
    sample_user.name = own.OWNER
    await db.flush()
    return SimpleNamespace(id=sample_user.id)  # the ORM row expires on every commit


async def _bank(db, user_id) -> str:
    bank = await finance_service.create_account(
        db,
        user_id,
        {"name": "HDFC Bank", "kind": "bank", "institution": "HDFC Bank", "last4": "9556"},
    )
    bank_id = bank.id
    await db.commit()
    return bank_id


async def _loan(db, user_id, *, as_of=None, balance=OUTSTANDING, institution="Bajaj Finserv"):
    loan = await finance_service.create_account(
        db,
        user_id,
        {
            "name": "Bajaj loan",
            "kind": "loan",
            "institution": institution,
            "last4": "4760",
            "balance_minor": balance,
        },
    )
    loan.balance_as_of = as_of
    loan_id = loan.id
    await db.commit()
    return loan_id


async def _pass(db, user_id, *emails):
    await _store(db, user_id, *emails)
    return await processor.process_pending(db, user_id, llm=corpus.RecordedLLM(EMAILS))


async def _balance(db, user_id, loan_id) -> int:
    await db.commit()
    db.expire_all()
    return (await finance_service.get_account(db, user_id, loan_id)).balance_minor


# --- The pure helper ------------------------------------------------------------


@pytest.mark.parametrize(
    ("balance", "as_of", "paid_on", "amount", "expected"),
    [
        (500, None, date(2026, 11, 10), 100, 400),  # no stated date: it lowers
        (500, datetime(2026, 11, 10), date(2026, 11, 10), 100, 500),  # on the day: already in
        (500, datetime(2026, 11, 10), date(2026, 11, 11), 100, 400),  # after: lowers
        (500, datetime(2026, 11, 10), date(2026, 11, 9), 100, 500),  # before: already in
        (50, None, date(2026, 11, 10), 100, 0),  # never below zero
        (0, None, date(2026, 11, 10), 100, 0),
        (500, None, None, 100, 400),  # an undated payment lowers
        (500, None, date(2026, 11, 10), 0, 500),  # nothing paid
    ],
)
def test_outstanding_after(balance, as_of, paid_on, amount, expected):
    assert own_money.outstanding_after(balance, as_of, paid_on, amount) == expected


# --- The rule -------------------------------------------------------------------


async def test_a_bajaj_debit_is_moved_bank_to_loan_and_lowers_the_outstanding(db, owner):
    bank = await _bank(db, owner.id)
    loan = await _loan(db, owner.id)
    overview = await finance_service.get_overview(db, owner.id)

    await _pass(db, owner.id, PAYMENT_MAIL)

    (row,) = await _rows(db, owner.id)
    assert row.direction == "transfer"
    assert row.account_id == bank and row.counter_account_id == loan
    assert row.amount_minor == PAYMENT
    assert await _balance(db, owner.id, loan) == OUTSTANDING - PAYMENT
    month = await own._month(db, owner.id)
    assert month.spent_minor == 0 and month.moved_minor == PAYMENT
    after = await finance_service.get_overview(db, owner.id)
    assert after.available_minor == overview.available_minor  # the loan is never Available


async def test_the_loan_outstanding_alone_does_not_move_available(db, owner):
    await _bank(db, owner.id)
    before = (await finance_service.get_overview(db, owner.id)).available_minor
    await _loan(db, owner.id, balance=OUTSTANDING * 3)
    assert (await finance_service.get_overview(db, owner.id)).available_minor == before


async def test_with_no_loan_account_the_row_stays_as_it_was(db, owner):
    await _bank(db, owner.id)
    await _pass(db, owner.id, PAYMENT_MAIL)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense" and row.counter_account_id is None
    assert "loan" in (row.tags or [])


async def test_two_bajaj_loans_are_ambiguous_so_the_row_stays_as_it_was(db, owner):
    await _bank(db, owner.id)
    await _loan(db, owner.id)
    await _loan(db, owner.id)
    await _pass(db, owner.id, PAYMENT_MAIL)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense" and row.counter_account_id is None


async def test_a_loan_at_another_lender_is_not_the_bajaj_loan(db, owner):
    await _bank(db, owner.id)
    loan = await _loan(db, owner.id, institution="HDB Financial")
    await _pass(db, owner.id, PAYMENT_MAIL)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense" and row.counter_account_id is None
    assert await _balance(db, owner.id, loan) == OUTSTANDING


async def test_a_payment_older_than_the_balance_report_does_not_lower_it(db, owner):
    await _bank(db, owner.id)
    loan = await _loan(db, owner.id, as_of=datetime(2026, 11, 11))  # report is newer
    await _pass(db, owner.id, PAYMENT_MAIL)  # paid 10 Nov
    (row,) = await _rows(db, owner.id)
    assert row.direction == "transfer" and row.counter_account_id == loan  # still Moved
    assert await _balance(db, owner.id, loan) == OUTSTANDING
    await _pass(db, owner.id, SECOND_MAIL)  # paid 12 Nov: after the report
    assert await _balance(db, owner.id, loan) == OUTSTANDING - PAYMENT
    loan_row = await finance_service.get_account(db, owner.id, loan)
    assert loan_row.balance_as_of == datetime(2026, 11, 11)  # a payment is not a statement


async def test_the_outstanding_never_goes_below_zero(db, owner):
    await _bank(db, owner.id)
    loan = await _loan(db, owner.id, balance=PAYMENT // 4)
    await _pass(db, owner.id, PAYMENT_MAIL)
    assert await _balance(db, owner.id, loan) == 0


# --- The one-time backfill ------------------------------------------------------


async def _marker(db, user_id):
    from sqlalchemy import select

    result = await db.execute(
        select(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == own_money.LOAN_BACKFILL_SOURCE,
        )
    )
    return result.scalar_one_or_none()


async def test_backfill_moves_an_answered_expense_once_and_is_idempotent(db, owner):
    await _bank(db, owner.id)
    await _pass(db, owner.id, PAYMENT_MAIL, SECOND_MAIL)  # no loan yet: spending
    first, second = await _rows(db, owner.id)
    first.status = "posted"  # the owner answered "spending" to its type question
    first.review_question = "₹1,00,000 to Bajaj Finance — spending or money moved?"
    second.status = "posted"
    second.user_edited = True  # the owner typed this one themselves
    await db.commit()
    loan = await _loan(db, owner.id)
    assert (await own._month(db, owner.id)).spent_minor == 2 * PAYMENT

    await own_money.loan_backfill_once(db, owner.id)

    first, second = await _rows(db, owner.id)
    assert first.direction == "transfer" and first.counter_account_id == loan
    assert second.direction == "expense" and second.counter_account_id is None
    assert await _balance(db, owner.id, loan) == OUTSTANDING - PAYMENT
    month = await own._month(db, owner.id)
    assert month.spent_minor == PAYMENT and month.moved_minor == PAYMENT
    assert (await _marker(db, owner.id)).watermark == own_money.LOAN_BACKFILL_VERSION

    await own_money.loan_backfill_once(db, owner.id)  # the marker holds
    await own_money.loan_payments_existing(db, owner.id)  # and the rows hold on a forced re-read
    assert await _balance(db, owner.id, loan) == OUTSTANDING - PAYMENT


async def test_backfill_waits_for_the_loan_account_and_marks_nothing_before_it(db, owner):
    await _bank(db, owner.id)
    await _pass(db, owner.id, PAYMENT_MAIL)
    await own_money.loan_backfill_once(db, owner.id)
    assert await _marker(db, owner.id) is None
    (row,) = await _rows(db, owner.id)
    assert row.direction == "expense"


async def test_backfill_skips_a_payment_the_loan_report_already_includes(db, owner):
    await _bank(db, owner.id)
    await _pass(db, owner.id, PAYMENT_MAIL)
    loan = await _loan(db, owner.id, as_of=datetime(2026, 11, 20))
    await own_money.loan_backfill_once(db, owner.id)
    (row,) = await _rows(db, owner.id)
    assert row.direction == "transfer" and row.counter_account_id == loan
    assert await _balance(db, owner.id, loan) == OUTSTANDING


# --- Lender-agnostic matching (T11) ---------------------------------------------

BAJAJ_VPA = (
    "Rs.100000.00 is debited from your account ending 9556 towards VPA "
    "bajajfinservlr.ccav＠hdfcbank (Bajaj Finance Limited) on 01-10-26"
)
HDFC_EMI = "Rs.25000.00 debited from your account ending 9556 towards EMI for loan a/c XX1234"
ALLIANZ = (
    "Rs.12000.00 is debited from your account ending 9556 towards "
    "Bajaj Allianz General Insurance on 01-10-26"
)


def _acct(id: str, kind: str, institution: str | None, last4: str | None = None):
    return FinanceAccount(id=id, kind=kind, institution=institution, last4=last4, name=id)


BANK = _acct("bank", "bank", "HDFC Bank", "9556")


def _debit(
    body: str, *owned: FinanceAccount, payees=(), lender_names=None, amount_minor=10_000_000
):
    return own_money.classify(
        side="debit",
        account=BANK,
        account_kind="bank",
        payees=list(payees),
        body=body,
        owner_name=None,
        owned=[BANK, *owned],
        lender_names=lender_names,
        amount_minor=amount_minor,
    )


def test_a_lender_vpa_moves_to_the_non_bank_loan():
    flow = _debit(BAJAJ_VPA, _acct("las", "loan", "Bajaj Finserv"))
    assert flow is not None and flow.rule == "loan_payment"
    assert flow.booking_type == "transfer" and flow.counter_account_id == "las"


def test_the_payee_alone_names_the_lender():
    flow = _debit("debited", _acct("las", "loan", "Bajaj Finance"), payees=["BAJAJ FINANCE LTD"])
    assert flow is not None and flow.counter_account_id == "las"


def test_the_newest_report_lender_name_names_the_lender():
    loan = _acct("las", "loan", "Acme Credit")  # the signer's name is not in the alert
    assert _debit(BAJAJ_VPA, loan) is None
    flow = _debit(BAJAJ_VPA, loan, lender_names={"las": "BAJAJ FINANCE LTD"})
    assert flow is not None and flow.counter_account_id == "las"


def test_a_bank_loan_matches_by_its_emi_digits():
    flow = _debit(HDFC_EMI, _acct("home", "loan", "HDFC Bank", "1234"))
    assert flow is not None and flow.rule == "loan_payment"
    assert flow.counter_account_id == "home"


def test_a_bank_loan_never_matches_by_the_bank_name():
    loan = _acct("home", "loan", "HDFC Bank", "1234")
    body = "Rs.500 debited from HDFC Bank a/c ending 9556 to hdfcbank merchant"
    assert _debit(body, loan, payees=["HDFC Bank"]) is None
    assert _debit(body, loan, lender_names={"home": "HDFC Bank Limited"}) is None


def test_another_company_of_the_same_family_is_not_the_loan():
    assert _debit(ALLIANZ, _acct("las", "loan", "Bajaj Finserv")) is None
    assert _debit(ALLIANZ, _acct("las", "loan", "Bajaj Finance")) is None


def test_short_lender_names_never_match():
    assert _debit("debited towards Bajaj Ltd", _acct("l", "loan", "Bajaj Ltd")) is None
    flow = _debit("debited to ABC", _acct("l", "loan", "ABCD"), lender_names={"l": "ABC Limited"})
    assert flow is None


def test_two_matching_loans_are_ambiguous():
    first, second = _acct("a", "loan", "Bajaj Finserv"), _acct("b", "loan", "Bajaj Finance")
    assert _debit(BAJAJ_VPA, first, second) is None


def test_the_emi_digits_pick_one_of_two_named_loans():
    first = _acct("a", "loan", "Bajaj Finserv", "1111")
    second = _acct("b", "loan", "Bajaj Finserv", "2222")
    flow = _debit(f"{BAJAJ_VPA} EMI for loan XX2222", first, second)
    assert flow is not None and flow.counter_account_id == "b"


def test_a_credit_is_never_a_loan_payment():
    flow = own_money.classify(
        side="credit",
        account=BANK,
        account_kind="bank",
        payees=[],
        body=BAJAJ_VPA,
        owner_name=None,
        owned=[BANK, _acct("las", "loan", "Bajaj Finserv")],
    )
    assert flow is None or flow.rule != "loan_payment"


async def test_an_hdfc_emi_debit_moves_to_the_hdfc_loan_end_to_end(db, owner):
    bank = await _bank(db, owner.id)
    loan = await finance_service.create_account(
        db,
        owner.id,
        {
            "name": "HDFC home loan",
            "kind": "loan",
            "institution": "HDFC Bank",
            "last4": "1234",
            "balance_minor": OUTSTANDING,
        },
    )
    loan.balance_as_of = None
    loan_id = loan.id
    await db.commit()
    received = datetime(2026, 11, 10, 5, 0)
    mail = own._hdfc(
        "hdfc-emi-1",
        "Debit alert: EMI",
        "HDFC Bank: Rs.100000.00 is debited from your account ending 9556 towards "
        f"EMI for loan a/c XX1234 on {received:%d-%m-%y}.",
        received,
        kind="bank_alert",
        amount="Rs.100000.00",
        counterparty="EMI for loan a/c XX1234",
        merchant="HDFC Bank",
        occurred_on=f"{received:%Y-%m-%d}",
        reference_id="EMI0001",
        title="EMI",
    )
    await _store(db, owner.id, mail)
    await processor.process_pending(db, owner.id, llm=corpus.RecordedLLM((mail,)))
    (row,) = await _rows(db, owner.id)
    assert row.direction == "transfer"
    assert row.account_id == bank and row.counter_account_id == loan_id
    assert await _balance(db, owner.id, loan_id) == OUTSTANDING - PAYMENT


async def test_lender_names_read_the_newest_ok_report(db, owner):
    loan_id = await _loan(db, owner.id, institution="Acme Credit")
    for n, (as_of, status, name) in enumerate(
        [
            (date(2026, 10, 1), "ok", "Old Name Limited"),
            (date(2026, 11, 1), "ok", "Bajaj Finance Ltd"),
            (date(2026, 11, 5), "failed", "Wrong Name"),
        ]
    ):
        record = FinanceSourceRecord(
            user_id=owner.id, source="gmail", external_message_id=f"rep-{n}", sender="x@y"
        )
        db.add(record)
        await db.flush()
        db.add(
            FinanceLoanReport(
                user_id=owner.id,
                source_record_id=record.id,
                account_id=loan_id,
                lender="acme",
                status=status,
                as_of=as_of,
                lender_name=name,
            )
        )
    await db.commit()
    owned = await own_money._owned_accounts(db, owner.id)
    names = await own_money._lender_names(db, owner.id, owned)
    assert names == {loan_id: "Bajaj Finance Ltd"}


def test_a_small_name_only_debit_to_the_lender_is_left_as_it_is():
    loan = _acct("las", "loan", "Bajaj Finance")
    loan.balance_minor = 100_000_000  # Rs 10,00,000
    small = _debit("debited", loan, payees=["Bajaj Finance Ltd"], amount_minor=299_900)
    assert small is None  # an EMI-card instalment, not the loan
    big = _debit("debited", loan, payees=["Bajaj Finance Ltd"], amount_minor=10_000_000)
    assert big is not None and big.counter_account_id == "las"


def test_a_name_only_debit_of_a_tenth_of_the_balance_moves():
    loan = _acct("las", "loan", "Bajaj Finance")
    loan.balance_minor = 3_000_000  # Rs 30,000: Rs 2,999 is under 10%, Rs 3,000 is 10%
    assert _debit("d", loan, payees=["Bajaj Finance"], amount_minor=299_900) is None
    assert _debit("d", loan, payees=["Bajaj Finance"], amount_minor=300_000) is not None


def test_a_name_only_debit_with_two_loans_at_the_lender_stays():
    one = _acct("a", "loan", "Bajaj Finance", "1111")
    two = _acct("b", "loan", "Bajaj Finance", "2222")
    assert _debit("d", one, two, payees=["Bajaj Finance"]) is None


def test_a_debit_that_names_the_loan_digits_moves_whatever_its_size():
    loan = _acct("home", "loan", "Bajaj Finance", "1234")
    loan.balance_minor = 100_000_000
    flow = _debit(HDFC_EMI, loan, amount_minor=100)
    assert flow is not None and flow.counter_account_id == "home"
