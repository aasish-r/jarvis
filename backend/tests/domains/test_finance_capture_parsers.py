"""Deterministic parser + classifier behaviour (#330).

Pinned fixtures are the parser contract: every allowlisted format extracts the
same typed fields, and the adversarial shapes (OTP, failed, request, promo, EMI,
missing amount, prompt injection) never become spending.
"""

from dataclasses import replace
from datetime import date

from app.domains.finance.capture import parsers
from tests.domains import finance_capture_fixtures as fixtures


def test_hdfc_card_spend_parses_typed_fields():
    parsed = parsers.parse_email(fixtures.HDFC_CARD_SPEND)
    assert parsed is not None
    assert parsed.parser_id == "hdfc_card_v1"
    assert parsed.kind == "expense"
    assert parsed.amount_minor == 600_000
    assert parsed.merchant == "CAR SERVICE"
    assert parsed.occurred_on == date(2026, 10, 26)
    assert parsed.account_last4 == "2210"
    assert parsed.account_kind == "credit_card"
    assert parsed.trusted is True


def test_icici_card_spend_parses_masked_card_identity():
    parsed = parsers.parse_email(fixtures.ICICI_CARD_SPEND)
    assert parsed is not None
    assert parsed.kind == "expense"
    assert parsed.amount_minor == 249_900
    assert parsed.merchant == "MYNTRA"
    assert parsed.account_last4 == "1234"
    assert parsed.trusted is True


def test_sbi_upi_debit_parses_reference_and_bank_identity():
    parsed = parsers.parse_email(fixtures.SBI_UPI_DEBIT)
    assert parsed is not None
    assert parsed.kind == "expense"
    assert parsed.amount_minor == 129_900
    assert parsed.account_last4 == "5678"
    assert parsed.account_kind == "bank"
    assert parsed.reference_id == "412345678901"
    assert parsed.merchant == "swiggy@ybl"


def test_axis_card_payment_classifies_as_transfer_not_spending():
    parsed = parsers.parse_email(fixtures.AXIS_CARD_PAYMENT)
    assert parsed is not None
    assert parsed.kind == "transfer"
    assert parsed.amount_minor == 1_840_000
    assert parsed.trusted is True


def test_kotak_salary_credit_classifies_as_income():
    parsed = parsers.parse_email(fixtures.KOTAK_SALARY_CREDIT)
    assert parsed is not None
    assert parsed.kind == "income"
    assert parsed.amount_minor == 15_000_000
    assert parsed.trusted is True


def test_hdfc_refund_reduces_spending():
    parsed = parsers.parse_email(fixtures.HDFC_REFUND)
    assert parsed is not None
    assert parsed.kind == "refund"
    assert parsed.amount_minor == 120_000
    assert parsed.merchant == "AMAZON"


def test_otp_failed_request_promo_are_never_bookable():
    for fixture in (
        fixtures.OTP_ALERT,
        fixtures.FAILED_ALERT,
        fixtures.PAYMENT_REQUEST_ALERT,
        fixtures.PROMO_ALERT,
    ):
        parsed = parsers.parse_email(fixture)
        assert parsed is not None, fixture.message_id
        assert parsed.kind == "ignored", (fixture.message_id, parsed)
        assert parsed.trusted is False


def test_emi_conversion_is_unknown_and_never_booked():
    parsed = parsers.parse_email(fixtures.EMI_CONVERSION_ALERT)
    assert parsed is not None
    assert parsed.kind == "unknown"
    assert "EMI" in (parsed.note or "")


def test_missing_amount_is_unknown_not_a_zero_expense():
    parsed = parsers.parse_email(fixtures.MISSING_AMOUNT_ALERT)
    assert parsed is not None
    assert parsed.kind == "unknown"
    assert parsed.amount_minor is None


def test_unknown_sender_has_no_parser():
    assert parsers.parse_email(fixtures.UNKNOWN_SENDER) is None


def test_prompt_injection_text_cannot_invent_an_amount():
    parsed = parsers.parse_email(fixtures.PROMPT_INJECTION_ALERT)
    assert parsed is not None
    # The first deterministic amount wins; the injected second amount is ignored.
    assert parsed.amount_minor == 120_000
    assert parsed.kind == "expense"
    assert parsed.merchant == "TOIT"


def test_suggested_head_is_deterministic_and_never_invents():
    assert parsers.suggest_head_name("HP Petrol") == "Fuel"
    assert parsers.suggest_head_name("Swiggy") == "Dining"
    assert parsers.suggest_head_name("Amazon") == "Shopping"
    assert parsers.suggest_head_name("Netflix") == "Subscriptions"
    assert parsers.suggest_head_name("BookMyShow") is None
    assert parsers.suggest_head_name(None) is None


def test_normalize_merchant_makes_cross_evidence_comparison_possible():
    assert parsers.normalize_merchant("  CAR   Service ") == "car service"
    assert parsers.normalize_merchant("Car-Service") == "car service"
    assert parsers.normalize_merchant(None) == ""


# --- Review remediation: trust, amount anchoring and card-bill sides ----------


def test_lookalike_sender_domains_are_not_trusted():
    for sender in (
        "HDFC Bank <alerts@hdfcbank.com.attacker.io>",
        "HDFC Bank <alerts@hdfcbank.com.evil.com>",
        "alerts@hdfcbank.net.attacker.io",
    ):
        parsed = parsers.parse_email(replace(fixtures.HDFC_CARD_SPEND, sender=sender))
        assert parsed is None, sender


def test_a_bank_owned_subdomain_still_matches():
    parsed = parsers.parse_email(
        replace(fixtures.HDFC_CARD_SPEND, sender="alerts@alerts.hdfcbank.net")
    )
    assert parsed is not None and parsed.trusted is True


def test_balance_first_alert_does_not_book_the_balance_as_spend():
    body = (
        "Avl Bal Rs 50,000.00. Rs 2,400.00 spent on your HDFC Bank Infinia card "
        "ending 2210 at HP PETROL on 26-10-26."
    )
    parsed = parsers.parse_email(replace(fixtures.HDFC_CARD_SPEND, body_text=body))
    assert parsed is not None
    assert parsed.amount_minor == 240_000
    assert parsed.kind == "expense"


def test_limit_first_alert_does_not_book_the_limit_as_spend():
    body = (
        "Avl limit Rs 4,42,600. Rs 6,000.00 spent on your HDFC Bank Infinia card "
        "ending 2210 at CAR SERVICE on 26-10-26."
    )
    parsed = parsers.parse_email(replace(fixtures.HDFC_CARD_SPEND, body_text=body))
    assert parsed is not None
    assert parsed.amount_minor == 600_000


def test_debit_side_card_bill_payment_classifies_as_transfer():
    body = "Rs 18,400.00 debited from A/c XX5678 towards your Axis Bank Credit Card on 28-10-2026."
    parsed = parsers.parse_email(replace(fixtures.SBI_UPI_DEBIT, body_text=body))
    assert parsed is not None
    assert parsed.kind == "transfer"
    assert parsed.amount_minor == 1_840_000
    # A transfer is bookable evidence, but its direction means it never counts as
    # spending; the matching card-side credit classifies as a transfer too.
    assert parsed.trusted is True
    card_side = parsers.classify(
        "Credit Card Payment Received",
        "Payment of INR 18,400.00 has been received towards your Axis Bank Credit Card.",
    )
    assert card_side[0] == "transfer"


def test_balance_not_spent_is_the_permanent_regex_shape():
    """Regression for the escaped-backspace bug: the boundary must be a real \\b."""
    assert "\x08" not in parsers._BALANCE_CLAUSE_RE.pattern


def test_balance_first_body_books_the_spend_not_the_balance():
    body = (
        "Avl Bal Rs 50,000.00 Spent Rs 2,400.00 on your HDFC Bank Infinia card "
        "ending 2210 at HP PETROL on 26-10-26."
    )
    parsed = parsers.parse_email(replace(fixtures.HDFC_CARD_SPEND, body_text=body))
    assert parsed is not None
    assert parsed.kind == "expense"
    assert parsed.amount_minor == 240_000
    assert parsed.trusted is True


def test_rs_abbreviation_with_a_space_is_not_split_away():
    parsed = parsers.parse_email(
        replace(
            fixtures.HDFC_CARD_SPEND,
            body_text=(
                "Rs. 2,400.00 spent on your HDFC Bank Infinia card ending 2210 "
                "at HP PETROL on 26-10-26."
            ),
        )
    )
    assert parsed is not None and parsed.amount_minor == 240_000
    assert parsed.kind == "expense"


def test_other_rupee_notations_parse():
    for amount_text in ("INR 2,400.00", "₹2,400.00", "Rs 2,400.00"):
        body = (
            f"{amount_text} spent on your HDFC Bank Infinia card ending 2210 at "
            "HP PETROL on 26-10-26."
        )
        parsed = parsers.parse_email(replace(fixtures.HDFC_CARD_SPEND, body_text=body))
        assert parsed is not None, amount_text
        assert parsed.amount_minor == 240_000, amount_text
