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


# --- DLT sender ids (#344) ---------------------------------------------------
#
# Real Indian SMS sender ids are `<two-letter operator>-<six-char header>-<type>`
# (e.g. ``AD-HDFCBK-S``). The operator code changes by circle and the trailing
# type letter differs per header (T transactional, S service, P promotional,
# G government), so both the phone filter and this server-side allowlist must
# reduce the id to its six-char header before matching.


def test_dlt_sender_ids_normalise_to_the_six_char_header():
    cases = {
        "AD-HDFCBK-S": "HDFCBK",
        "VM-HDFCBK-T": "HDFCBK",
        "JX-HDFCBK-S": "HDFCBK",
        "HDFCBK": "HDFCBK",
        "hdfcbk-s": "HDFCBK",
        "BP-ICICIT-S": "ICICIT",
        "VA-DOPBNK-G": "DOPBNK",
        " Airtel-S ": "AIRTEL",
        "+918639271701": "+918639271701",
        "57575022": "57575022",
    }
    for sender, expected in cases.items():
        assert parsers.normalize_sms_sender(sender) == expected, sender


def test_real_dlt_bank_senders_resolve_an_allowlisted_parser():
    for sender in (
        "AD-HDFCBK-S",
        "VM-HDFCBK-T",
        "AD-HDFCBN-S",
        "JX-ICICIT-S",
        "AX-ICICIT-S",
        "VP-KOTAKB-S",
        "VK-UTKSPR-S",
        "VA-DOPBNK-G",
        "AD-IPBMSG-S",
    ):
        assert parsers.device_parser_for("sms", sender) is not None, sender


def test_non_bank_and_lookalike_senders_are_rejected():
    for sender in (
        "AD-AMAZON",
        "AD-HDFCBKT-T",
        "AD-AIRTEL-S",
        "+918639271701",
        "57575022",
    ):
        assert parsers.device_parser_for("sms", sender) is None, sender
