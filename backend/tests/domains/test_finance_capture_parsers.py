"""Deterministic parser + classifier behaviour (#330).

Pinned fixtures are the parser contract: every allowlisted format extracts the
same typed fields, and the adversarial shapes (OTP, failed, request, promo, EMI,
missing amount, prompt injection) never become spending.
"""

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
