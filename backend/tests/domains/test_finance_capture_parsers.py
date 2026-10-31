"""Deterministic phone parser/classifier behaviour (#331).

Pinned SMS/notification formats are the parser contract: every allowlisted
template extracts the same typed fields, and adversarial shapes (OTP, failed,
promo, missing/balance-only amounts) never become spending.
"""

from datetime import date

from app.domains.finance.capture import parsers


def test_bank_sms_debit_parses_typed_fields():
    parsed = parsers.parse_device_capture(
        "sms",
        "HDFCBK",
        None,
        "Rs 2,400.00 spent on your HDFC Bank Credit Card ending 2210 at HP PETROL "
        "on 26-10-26. Avl Bal Rs 50,000.00",
    )
    assert parsed is not None
    assert parsed.kind == "expense"
    assert parsed.amount_minor == 240_000
    assert parsed.merchant == "HP PETROL"
    assert parsed.occurred_on == date(2026, 10, 26)
    assert parsed.account_last4 == "2210"
    assert parsed.account_kind == "credit_card"
    assert parsed.trusted is True


def test_balance_first_sms_books_the_spend_not_the_balance():
    parsed = parsers.parse_device_capture(
        "sms",
        "HDFCBK",
        None,
        "Avl Bal Rs 50,000.00. Spent Rs 2,400.00 on your HDFC Bank Infinia card "
        "ending 2210 at HP PETROL on 26-10-26.",
    )
    assert parsed is not None
    assert parsed.kind == "expense"
    assert parsed.amount_minor == 240_000


def test_abbreviated_and_symbol_rupee_notations_parse():
    for amount_text in ("Rs. 2,400.00", "INR 2,400.00", "₹2,400.00", "Rs 2,400.00"):
        parsed = parsers.parse_device_capture(
            "sms",
            "HDFCBK",
            None,
            f"{amount_text} spent on your HDFC Bank card ending 2210 at HP PETROL on 26-10-26.",
        )
        assert parsed is not None, amount_text
        assert parsed.amount_minor == 240_000, amount_text


def test_phone_notification_parses_upi_payment():
    parsed = parsers.parse_device_capture(
        "phone",
        "com.google.android.apps.nbu.paisa.user",
        "Payment successful",
        "You paid ₹250.00 to Swiggy on 31 Oct 2026 via Google Pay.",
    )
    assert parsed is not None
    assert parsed.kind == "expense"
    assert parsed.amount_minor == 25_000
    assert parsed.merchant == "Swiggy"
    assert parsed.account_last4 is None


def test_card_bill_payment_is_a_transfer_not_spending():
    parsed = parsers.parse_device_capture(
        "sms",
        "AXISBK",
        None,
        "Rs 18,400.00 debited from A/c XX5678 towards your Axis Bank Credit Card on 28-10-2026.",
    )
    assert parsed is not None
    assert parsed.kind == "transfer"
    assert parsed.amount_minor == 1_840_000


def test_non_material_messages_are_ignored():
    bodies = (
        "123456 is your OTP for a transaction of Rs 6,000.00 on your HDFC Bank card ending 2210.",
        "Transaction of Rs 500.00 on your HDFC Bank Credit Card XX1234 at UBER was declined due to insufficient limit.",
        "Exclusive offer for your HDFC Bank Credit Card. Get 10% cashback on shopping.",
    )
    for body in bodies:
        parsed = parsers.parse_device_capture("sms", "HDFCBK", None, body)
        assert parsed is not None, body
        assert parsed.kind == "ignored", body
        assert parsed.amount_minor is None


def test_unallowlisted_sender_has_no_candidate():
    assert (
        parsers.parse_device_capture("sms", "AMZNIN", None, "Rs 2,299.00 spent on Amazon.") is None
    )
    assert (
        parsers.parse_device_capture(
            "phone", "com.amazon.mShop.android", "Order", "You paid ₹2,299.00."
        )
        is None
    )


def test_unrecognisable_credit_stages_as_unknown():
    parsed = parsers.parse_device_capture(
        "sms",
        "HDFCBK",
        None,
        "Rs 1,200.00 credited to your HDFC Bank credit card ending 2210 on 26-10-26.",
    )
    assert parsed is not None
    assert parsed.kind == "unknown"
    assert parsed.amount_minor == 120_000
    assert parsed.trusted is False
