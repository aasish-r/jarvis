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
        "JM-UTKBNK-S": "UTKBNK",
        "AD-HDFCBK-P": "AD-HDFCBK-P",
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
        "JM-UTKBNK-S",
        "VA-DOPBNK-G",
        "AD-IPBMSG-S",
        "VM-UCOBNK-S",
    ):
        assert parsers.device_parser_for("sms", sender) is not None, sender


def test_non_bank_and_lookalike_senders_are_rejected():
    for sender in (
        "AD-AMAZON",
        "AD-HDFCBKT-T",
        "AD-AIRTEL-S",
        "AD-HDFCBK-P",
        "VM-HDFCBK-P",
        "+918639271701",
        "57575022",
    ):
        assert parsers.device_parser_for("sms", sender) is None, sender


def test_android_and_backend_capture_allowlists_stay_in_sync():
    """The phone filters on the same allowlists; drifting one side fails here."""
    import re
    from pathlib import Path

    client = (
        Path(__file__).resolve().parents[3]
        / "mobile"
        / "android-wellbeing-app"
        / "src"
        / "main"
        / "kotlin"
        / "com"
        / "jarvis"
        / "wellbeing"
        / "finance"
        / "FinanceCaptureConfig.kt"
    ).read_text(encoding="utf-8")

    sms_block = re.search(r"BANK_SMS_SENDERS: Set<String> = setOf\((.*?)\)", client, re.S)
    assert sms_block is not None
    client_sms = tuple(re.findall(r'"([A-Z0-9]+)"', sms_block.group(1)))
    assert sorted(client_sms) == sorted(parsers._BANK_SMS_SENDERS)

    app_block = re.search(r"ALLOWED_APPS: List<AllowedApp> = listOf\((.*?)\)\n", client, re.S)
    assert app_block is not None
    client_apps = tuple(re.findall(r'AllowedApp\("([a-z0-9._]+)"', app_block.group(1)))
    expected_apps = (
        "com.axis.mobile",
        "com.csam.icici.bank.imobile",
        "com.google.android.apps.nbu.paisa.user",
        "com.kotak.mahindra.bank",
        "com.phonepe.app",
        "com.sbi.lotusintouch",
        "com.snapwork.hdfc",
        "in.org.npci.upiapp",
        "net.one97.paytm",
    )
    assert sorted(client_apps) == sorted(expected_apps)


# --- Classifier guards before live auto-post (#346) --------------------------
#
# Live SMS can auto-post a trusted+complete parse, so the classifier must never
# turn a statement total or an account transfer into spending.


def test_statement_and_bill_summary_forms_are_ignored():
    bodies = (
        "ICICI Bank Credit Card XX8003 Statement is sent to a@b.com. Total of Rs "
        "1,48,036.14 or minimum of Rs 7,410.00 is due by 30-OCT-26.",
        "HDFC Bank Credit Card XX9649 Statement: Total due amt: Rs.9,838.00 "
        "Min due amt: Rs.500.00 Due by:02-10-2025.",
        "Your Oct-2026 statement for SuperCard is ready with TAD: INR 5,746.81, "
        "MAD: INR 287.34. Pay by 15 Oct.",
        "Hi, Hope you love using your Federal One Credit Card! Your June-2026 bill "
        "of Rs.0.00 is ready. Please pay by 07 Jul, 2026.",
    )
    for body in bodies:
        parsed = parsers.parse_device_capture("sms", "AD-HDFCBK-S", None, body)
        assert parsed is not None, body
        assert parsed.kind == "ignored", body
        assert parsed.amount_minor is None, body
        assert parsed.trusted is False, body


def test_account_transfers_classify_as_transfer_not_expense():
    bodies = (
        "IMPS INR 1,00,000.00 sent from HDFC Bank A/c XX9556 to A/c 4522 on 12-05-2026.",
        "ICICI Bank Acct XX947 debited with Rs 12,000.00 on 17-Jul-26 & Acct XX556 "
        "credited.IMPS:619810356200.",
        "A/C X3046 Debit:Rs. 57,000.00 for NEFT to Hdfc on 29-JUL-26 Ref IPOSH00360431421.",
        "ICICI Bank Account XX947 credited:Rs. 21,270.00 on 29-Aug-26. Info NEFT-SBIN126241261355.",
    )
    for body in bodies:
        parsed = parsers.parse_device_capture("sms", "AD-HDFCBK-S", None, body)
        assert parsed is not None, body
        assert parsed.kind == "transfer", body
        assert parsed.trusted is True, body


def test_promotional_wording_with_a_debit_verb_is_staged_not_booked():
    parsed = parsers.parse_device_capture(
        "sms",
        "AD-HDFCBK-S",
        None,
        "You have spent Rs 45,000.00 on your HDFC Bank Card ending 2210. "
        "Get 5% cashback. Offer valid till 31-12-2026.",
    )
    assert parsed is not None
    assert parsed.kind == "unknown"
    assert parsed.trusted is False


def test_last_digits_are_read_from_real_card_and_account_forms():
    cases = {
        "Spent Rs.1,006.68 On HDFC Bank Card 9649 At SAMPLE STORE On 2026-10-31:11:34:55.": "9649",
        "Dear Customer, your SuperCard 0618 debited for INR 1,300.00 on 30 Oct 2026.": "0618",
        "ICICI Bank Acc XX947 debited Rs. 2,500.00 on 31-Oct-2026.": "947",
        "Debited from A/c XX1234 on 31-10-26 to VPA amazon@apl.": "1234",
    }
    for body, last4 in cases.items():
        parsed = parsers.parse_device_capture("sms", "AD-HDFCBK-S", None, body)
        assert parsed is not None, body
        assert parsed.account_last4 == last4, body


def test_cash_withdrawals_and_explicit_transfers_are_not_expenses():
    bodies = (
        "ICICI Bank Acct XX947 debited for Rs 5,000.00 on 12-05-2026 at SBI ATM. Cash withdrawal.",
        "Your Account XX4315 is debited INR 10824.00 on 12-05-2026 by Trf.",
    )
    for body in bodies:
        parsed = parsers.parse_device_capture("sms", "AX-ICICIT-S", None, body)
        assert parsed is not None, body
        assert parsed.kind == "transfer", body
        assert parsed.trusted is True, body


def test_reversals_and_interest_win_over_the_account_transfer_phrasing():
    reversal = parsers.parse_device_capture(
        "sms",
        "AX-ICICIT-S",
        None,
        "Dear Customer, your ICICI Bank Account XXX947 has been credited with "
        "Rs 75000.00 on 12-05-2026 as reversal of transaction.",
    )
    assert reversal is not None
    assert reversal.kind == "refund"
    assert reversal.trusted is True

    interest = parsers.parse_device_capture(
        "sms",
        "AX-ICICIT-S",
        None,
        "FD interest credited Rs 2,000.00 to your account XX947 on 12-05-2026.",
    )
    assert interest is not None
    assert interest.kind == "income"
    assert interest.trusted is True


def test_overseas_remittance_debit_stages_instead_of_booking():
    parsed = parsers.parse_device_capture(
        "sms",
        "AX-ICICIT-S",
        None,
        "ICICI Bank Acc XX947 debited Rs. 1,06,874.75 on 31-Oct-26 InfoNRS*USD1108.8.Avl Bal Rs. 1,963.97.",
    )
    assert parsed is not None
    assert parsed.kind == "unknown"
    assert parsed.trusted is False
