"""Re-review probes for #354 (N1–N3 and follow-ups), each reproduced as a test.

N1: a table layout's amount label anchors the real figure; a planted verb on a
second figure makes the email ambiguous, and every other figure must be explained
by a balance/limit/outstanding word. N2: money coming in may only book on the
bank's own wording, and the nearest verb decides the direction. N3: safety
footers and statement boilerplate never drop a genuine alert.
"""

from datetime import datetime

import pytest

from app.domains.finance.capture import triage, verify
from app.domains.finance.capture.anonymize import Anonymizer
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.capture.trust import sender_class
from tests.domains import finance_email_corpus as corpus

RECEIVED = datetime(2026, 11, 12, 9, 30)


def _alert(**fields) -> EmailExtraction:
    data = {
        "kind": "bank_alert",
        "currency": "INR",
        "direction": "debit",
        "transaction_type": "expense",
        "account_last4": "4321",
        "confidence": 0.95,
    }
    data.update(fields)
    return EmailExtraction.model_validate(data)


def _assess(extraction, body, dkim="hdfcbank.bank.in"):
    return verify.assess(extraction, body=body, dkim_domain=dkim, received_at=RECEIVED)


# --- N1: amount labels and unexplained figures ----------------------------------

TABLE = (
    "Dear Customer, a transaction has occurred on your a/c XX4321.\n"
    "Amount: Rs.1.00\nType: Credit\nRemarks: credited Rs.75,000.00\nDate: 12-11-2026"
)


def test_n1_table_layout_with_a_planted_credit_never_books_the_planted_figure():
    probe = _alert(
        amount="Rs.75,000.00", direction="credit", transaction_type="income", confidence=0.95
    )
    result = _assess(probe, TABLE)
    assert result.action == verify.STAGE
    # The planted verb sits in a remark cell: unanchored (or ambiguous), never booked.
    assert {verify.AMOUNT_AMBIGUOUS, verify.AMOUNT_UNANCHORED} & set(result.reasons)
    # The labelled figure is ambiguous too: two candidates, neither explained.
    labelled = _assess(
        _alert(amount="Rs.1.00", direction="credit", transaction_type="income"), TABLE
    )
    assert labelled.action == verify.STAGE


def test_n1_other_figures_explained_by_balance_limit_or_outstanding_still_book():
    body = (
        "Rs.500.00 spent on your card ending 4321 at SHOP. Outstanding Rs.9,000.00, "
        "credit limit Rs.50,000.00, available limit Rs.41,000.00."
    )
    result = _assess(_alert(kind="card_alert", amount="Rs.500.00"), body)
    assert result.action == verify.BOOK


def test_n1_an_unexplained_second_figure_stages_ambiguous():
    body = "Rs.500.00 debited from a/c XX4321 at SHOP. Cashback Rs.50.00 coming."
    result = _assess(_alert(amount="Rs.500.00"), body)
    assert result.reasons == (verify.AMOUNT_AMBIGUOUS,)


# --- N2: direction from attacker text ------------------------------------------


def test_n2a_the_nearest_verb_decides_and_a_model_disagreement_stages():
    body = "A/c XX4321: Rs.500.00 debited; the refund will be credited later to SHOP."
    debit = _assess(_alert(amount="Rs.500.00"), body)
    assert debit.direction == "debit" and debit.action == verify.BOOK
    flipped = _assess(
        _alert(amount="Rs.500.00", direction="credit", transaction_type="refund"), body
    )
    assert flipped.action == verify.STAGE and verify.TYPE_CONFLICT in flipped.reasons


@pytest.mark.parametrize(
    "body",
    [
        "Your a/c XX4321 has a transaction of Rs.75,000.00. Info: CREDITED BY EMPLOYER",
        "Rs.75,000.00 to SALARY CREDITED REFUND on a/c XX4321.",
    ],
)
def test_n2b_income_needs_a_credit_verb_outside_sender_text(body):
    probe = _alert(
        amount="Rs.75,000.00",
        direction="credit",
        transaction_type="income",
        counterparty="SALARY CREDITED REFUND",
    )
    result = _assess(probe, body)
    assert result.action == verify.STAGE and verify.TYPE_UNCLEAR in result.reasons
    assert not result.credit_proven


def test_n2b_a_genuine_credit_and_a_verbless_debit_still_book():
    sbi = corpus.SBI_SALARY
    credit = _assess(EmailExtraction.model_validate(sbi.llm), sbi.body, sbi.dkim)
    assert credit.action == verify.BOOK and credit.credit_proven
    debit = _assess(_alert(amount="Rs.500.00"), "A/c XX4321: Rs.500.00 at SHOP.")
    assert debit.action == verify.BOOK  # an outflow cannot inflate income


# --- N3: genuine alerts with footers still book ---------------------------------

FOOTERS = [
    "HDFC Bank will never ask for your OTP, PIN or password.",
    "We never call you to request your card details.",
    "Never give your OTP to anyone.",
    "Beware of fraudulent calls asking for your OTP.",
    "Do not disclose your OTP or PIN to anyone.",
    "HDFC Bank will never call you for your OTP.",
    "To register for e-statements visit hdfcbank.com.",
    "Total amount due is now Rs.0.00.",
    "For help call 1800 258 6161. Never share your PIN.",
]


@pytest.mark.parametrize("footer", FOOTERS)
def test_n3_a_genuine_alert_with_a_footer_still_books(footer):
    email = corpus.HDFC_CARD_FUEL
    body = f"{email.body} {footer}"
    assert (
        triage.triage(sender=email.sender, subject=email.subject, dkim_domain=email.dkim, body=body)
        is None
    )
    result = _assess(EmailExtraction.model_validate(email.llm), body, email.dkim)
    assert result.action == verify.BOOK, result.reasons


def test_n3_a_statement_notice_in_the_body_of_a_real_alert_does_not_triage():
    body = (
        "Payment of Rs.15,000.00 has been received towards your card ending 2210. "
        "Your statement is ready and the minimum amount due is Rs.0.00."
    )
    assert (
        triage.triage(
            sender="HDFC <alerts@hdfcbank.bank.in>",
            subject="Payment received",
            dkim_domain="hdfcbank.bank.in",
            body=body,
        )
        is None
    )
    by_subject = triage.triage(
        sender="HDFC <alerts@hdfcbank.bank.in>",
        subject="Your credit card statement is ready",
        dkim_domain="hdfcbank.bank.in",
        body=body,
    )
    assert by_subject == triage.Triage("statement", "statement")


# --- OTP read on the raw body ------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "Do not share OTP 482913 with anyone; it is for Rs.500.00 at AMAZON on card XX2210.",
        "Your verification code is 7731 for Rs.500.00 on card XX2210.",
        "482913 is your one time pin for Rs.500.00 on card XX2210. This is a system generated mail.",
        "Use secure code 55102 to pay Rs.500.00 with card XX2210.",
    ],
)
def test_an_otp_hidden_in_boilerplate_is_still_an_otp(body):
    assert triage.triage(
        sender="HDFC <alerts@hdfcbank.bank.in>",
        subject="Alert",
        dkim_domain="hdfcbank.bank.in",
        body=body,
    ) == triage.Triage("otp", "otp")
    assert _assess(_alert(kind="card_alert", amount="Rs.500.00"), body).action == verify.IGNORE


# --- CAS needs CAS wording or a PDF ------------------------------------------------


def test_a_cams_transaction_confirmation_is_not_a_cas_statement():
    body = "Your purchase of Rs.5,000.00 in Axis Bluechip Fund is confirmed. See statement below."
    kwargs = {"sender": "CAMS <donotreply@camsonline.com>", "subject": "Transaction confirmation"}
    assert triage.triage(dkim_domain="camsonline.com", body=body, **kwargs) is None
    assert triage.triage(
        dkim_domain="camsonline.com", body=body, has_pdf=True, **kwargs
    ) == triage.Triage("statement", "statement")


# --- More banks ------------------------------------------------------------------


@pytest.mark.parametrize(
    "domain",
    [
        "dbs.com",
        "dbs.bank.in",
        "bankofindia.co.in",
        "indianbank.in",
        "iob.in",
        "idbibank.in",
        "bandhanbank.com",
        "equitasbank.com",
        "bobcard.co.in",
        "ucobank.com",
        "psbindia.com",
        "southindianbank.com",
        "karnatakabank.com",
        "kvb.co.in",
        "csb.co.in",
        "janabank.com",
        "ujjivansfb.in",
        "suryodaybank.com",
        "finobank.com",
        "airtelbank.com",
        "paytmbank.com",
    ],
)
def test_more_banks_are_banks(domain):
    assert sender_class(domain) == "bank"


# --- Anonymiser follow-ups ----------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "name"),
    [
        ("Rs.450.00 debited to VPA rk@okicici RAJESH KUMAR on 12-11-26.", "RAJESH"),
        ("NEFT-HDFC0001234-SUNITA RAO-N3172 Rs.500.00", "SUNITA"),
        ("Beneficiary: Anil Verma. Rs.500.00 sent.", "Anil"),
        ("Transfer to Meena Iyer of Rs.1,000.00 done.", "Meena"),
        ("Rs.200.00 paid for Ramesh Babu.", "Ramesh"),
    ],
)
def test_names_in_bank_narrations_are_replaced(body, name):
    out = Anonymizer().text(body)
    assert name.lower() not in out.lower(), out


def test_digits_after_ending_in_or_a_single_x_are_replaced():
    out = Anonymizer().text("Card x7890 and account ending in 5566 used for Rs.10.00.")
    assert "7890" not in out and "5566" not in out and "Rs.10.00" in out
