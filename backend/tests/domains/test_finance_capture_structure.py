"""Booking-gate robustness (#354): sender text is found structurally, figures are normalised.

1. Text the sender writes — a card descriptor after "at", a payee after "to/by/from
   VPA", a UPI/NEFT narration, a remark cell, a parenthesised note — is located from
   the email's own structure, not from what the model chose to report. A verb inside
   it never proves money came in, and it never anchors an amount.
2. Balance / limit / due words inside that sender text never explain a figure away.
3. Text is NFKC-normalised before money parsing: full-width digits, ``₨`` and
   other compatibility forms verify exactly as their ASCII forms, and
   zero-width / bidi controls are stripped.
"""

from datetime import datetime

import pytest

from app.domains.finance.capture import amounts, verify
from app.domains.finance.capture.extraction import EmailExtraction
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


# --- 1. credits need bank wording outside structural sender text -----------------


def test_a_card_descriptor_saying_refund_credited_never_proves_a_refund():
    # The model omits the merchant, so model-reported spans exclude nothing.
    body = (
        "Dear Card Member, Thank you for using your HDFC Bank Credit Card ending 2210 for "
        "Rs.3,883.00 at REFUND CREDITED STORE on 12-11-2026 09:14:02."
    )
    probe = _alert(
        kind="card_alert",
        amount="Rs.3,883.00",
        account_last4="2210",
        direction="credit",
        transaction_type="refund",
        merchant=None,
        counterparty=None,
    )
    result = _assess(probe, body)
    assert result.action == verify.STAGE
    assert not result.credit_proven


def test_a_upi_payee_named_credited_never_proves_income():
    body = (
        "Dear Customer, your a/c XX4321 has a UPI transaction of Rs.500.00 by VPA "
        "promo@ybl AMOUNT CREDITED TO YOU on 12-11-26."
    )
    probe = _alert(
        kind="upi_alert",
        amount="Rs.500.00",
        direction="credit",
        transaction_type="income",
        counterparty=None,
    )
    result = _assess(probe, body)
    assert result.action == verify.STAGE and verify.TYPE_UNCLEAR in result.reasons


def test_a_far_credit_verb_is_not_proof():
    body = "Rs.500.00 to a/c XX4321 on 12-11-26, and the amount is to be credited."
    probe = _alert(amount="Rs.500.00", direction="credit", transaction_type="income")
    assert _assess(probe, body).action == verify.STAGE


@pytest.mark.parametrize(
    "email", [corpus.SBI_SALARY, corpus.IPPB_CREDIT, corpus.KOTAK_REFUND], ids=lambda e: e.id
)
def test_genuine_credits_still_book(email):
    result = _assess(EmailExtraction.model_validate(email.llm), email.body, email.dkim)
    assert result.action == verify.BOOK and result.credit_proven


@pytest.mark.parametrize(
    "email",
    [
        corpus.HDFC_CARD_FUEL,
        corpus.HDFC_UPI_SWIGGY,
        corpus.ICICI_CARD_AMAZON,
        corpus.AXIS_UPI_ZEPTO,
        corpus.UTKARSH_FASTAG,
        corpus.HSBC_CARD,
        corpus.UNKNOWN_HEAD,
        corpus.HDFC_CARD_BILL_PAID,
    ],
    ids=lambda e: e.id,
)
def test_genuine_debits_still_book(email):
    result = _assess(EmailExtraction.model_validate(email.llm), email.body, email.dkim)
    assert result.action == verify.BOOK, result.reasons


# --- 2. balance words in sender text explain nothing -------------------------------

PLANTED = (
    "Dear Customer, Rs.1.00 credited to your a/c XX4321 on 12-11-26. "
    "Remarks: DEBITED Rs.75,000.00 avl bal Rs.1.00"
)


def test_a_remark_with_a_verb_and_a_balance_never_posts_the_planted_figure():
    as_spend = _alert(amount="Rs.75,000.00", direction="debit", transaction_type="expense")
    assert _assess(as_spend, PLANTED).action == verify.STAGE
    as_income = _alert(amount="Rs.75,000.00", direction="credit", transaction_type="income")
    assert _assess(as_income, PLANTED).action == verify.STAGE


def test_a_period_inside_a_remark_cannot_escape_it():
    # The remark ends its "sentence" early, so its verb and balance words sit
    # outside the remark span — but the bank's own figure is pointed at by the
    # bank's verb, so it is a competing amount, never explained away.
    body = (
        "Dear Customer, Rs.1.00 credited to your a/c XX4321 on 12-11-26. "
        "Remarks: x. CREDITED Rs.75,000.00 Avl bal Rs.1.00"
    )
    probe = _alert(amount="Rs.75,000.00", direction="credit", transaction_type="income")
    result = _assess(probe, body)
    assert result.action == verify.STAGE and verify.AMOUNT_AMBIGUOUS in result.reasons


def test_balance_words_inside_sender_text_do_not_count():
    anchoring = amounts.anchor(
        "Rs.500.00 debited from a/c XX4321 to VPA shop@ybl AVL BAL Rs.9,999.00 on 12-11-26."
    )
    assert 999_900 not in anchoring.balance
    assert anchoring.transaction == {50_000: {"debit"}}


# --- 3. normalised figures --------------------------------------------------------


def test_full_width_digits_and_the_rupee_sign_verify_like_ascii():
    ascii_body = "Rs.3,883.00 spent on your card ending 2210 at FUELS."
    wide_body = "Ｒｓ．３，８８３．００ spent on your card ending ２２１０ at FUELS."
    rupee_sign = "₨ 3,883.00 spent on your card ending 2210 at FUELS."
    probe = _alert(kind="card_alert", amount="Rs.3,883.00", account_last4="2210")
    for body in (ascii_body, wide_body, rupee_sign):
        result = _assess(probe, body)
        assert result.action == verify.BOOK, (body, result.reasons)
        assert result.amount_minor == 388_300 and result.account_last4 == "2210"
    assert amounts.parse_amount_minor("₨ ３，８８３") == 388_300


def test_hidden_controls_and_mixed_scripts_cannot_make_a_figure():
    # Zero-width and bidi controls inside a figure are stripped, not split on.
    assert amounts.body_amounts("Rs.3,8​83.00 spent") == [388_300]
    assert amounts.body_amounts("Rs.3,8‮83.00 spent") == [388_300]
    # A Cyrillic "О" in place of a zero is not a digit: no figure appears.
    assert amounts.body_amounts("Rs.5О0.00 spent") == []
    body = "Rs.500.00 spent on card ending 2210 at SHOP. Ref Rs.5О00.00"
    probe = _alert(kind="card_alert", amount="Rs.500.00", account_last4="2210")
    assert _assess(probe, body).action == verify.BOOK
