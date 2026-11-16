"""The trust boundary for email capture (#354): code proves what the model read.

Pure functions only — amounts are compared in integer paise under tolerant
Indian formatting, and money-moving senders must carry a DKIM-authenticated bank
domain. Nothing here touches a database or a model.
"""

import pytest

from app.domains.finance.capture.amounts import amount_in_body, parse_amount_minor
from app.domains.finance.capture.trust import (
    BANK_DKIM_DOMAINS,
    INVESTMENT_DKIM_DOMAINS,
    institution_for_domain,
    sender_class,
)

# --- parse_amount_minor -------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "minor"),
    [
        ("Rs.1,23,456.50", 12_345_650),
        ("Rs 500", 50_000),
        ("INR 1234.5", 123_450),
        ("₹ 2,000", 200_000),
        ("1,99,473.16", 19_947_316),
        ("Rs. 3,883.00", 388_300),
        ("INR 1,234.00", 123_400),
        ("₹459", 45_900),
        ("Rs.500/-", 50_000),
        ("12,345 INR", 1_234_500),
        ("1,234,567.89", 123_456_789),
        ("  Rs:  75.5 ", 7_550),
        ("0.50", 50),
    ],
)
def test_parse_amount_minor_reads_indian_and_western_formats(text, minor):
    assert parse_amount_minor(text) == minor


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "abc",
        "Rs.",
        "1.234",  # three decimals is not a rupee amount
        "1,2,3",
        "-500",
        "Rs 500 and Rs 600",
        "five hundred",
        "1e5",
    ],
)
def test_parse_amount_minor_rejects_non_amounts(text):
    assert parse_amount_minor(text) is None


def test_parse_amount_never_uses_float():
    # 0.1 + 0.2 style drift would surface here.
    assert parse_amount_minor("Rs 0.30") == 30
    assert parse_amount_minor("Rs 1,00,00,000.07") == 1_000_000_007


# --- amount_in_body -----------------------------------------------------------

HDFC_UPI = (
    "Dear Customer, Rs.500.00 has been debited from account **4321 to VPA "
    "swiggy@ybl SWIGGY on 12-11-26. Your UPI transaction reference number is "
    "431298765432. Avl bal: INR 1,23,456.50"
)


@pytest.mark.parametrize(
    "amount",
    ["Rs.500.00", "500", "Rs 500", "INR 500.00", "₹500", "500.00"],
)
def test_amount_in_body_matches_the_same_paise_value_in_any_format(amount):
    assert amount_in_body(amount, HDFC_UPI)


def test_balance_line_verifies_too():
    assert amount_in_body("INR 1,23,456.50", HDFC_UPI)
    assert amount_in_body("123456.50", HDFC_UPI)


@pytest.mark.parametrize(
    "amount",
    [
        "Rs 5,000",  # not in the body
        "Rs 50.00",  # a prefix of 500.00 is not 500.00
        "Rs 4321",  # the account digits are not an amount
        "431298765432",  # nor is the reference number
    ],
)
def test_amount_in_body_rejects_values_the_body_does_not_state(amount):
    assert not amount_in_body(amount, HDFC_UPI)


def test_amount_in_body_compares_paise_not_strings():
    assert amount_in_body("Rs 1,23,456.5", HDFC_UPI)
    assert not amount_in_body("Rs 1,23,456.51", HDFC_UPI)


def test_a_bare_integer_without_currency_is_not_proof():
    body = "Your card ending 5000 was used. Ref 778899."
    assert not amount_in_body("5000", body)
    assert not amount_in_body("Rs 5000", body)
    assert not amount_in_body("778899", body)


def test_a_grouped_or_decimal_number_without_currency_is_proof():
    body = "Order total 1,99,473.16 charged to your card."
    assert amount_in_body("1,99,473.16", body)
    assert amount_in_body("Rs 1,99,473.16", body)
    assert amount_in_body("199473.16", body)


def test_currency_after_the_number_counts():
    assert amount_in_body("Rs 2,500", "A payment of 2,500 INR was received.")
    assert amount_in_body("Rs 2,500", "Paid Rs 2,500/- to the merchant.")


def test_amount_in_body_rejects_unparseable_or_zero_amounts():
    assert not amount_in_body(None, HDFC_UPI)
    assert not amount_in_body("", HDFC_UPI)
    assert not amount_in_body("Rs 0", "Rs 0 spent")
    assert not amount_in_body("fifty thousand", "fifty thousand")


def test_amount_embedded_in_a_longer_number_does_not_verify():
    body = "INR 15,000.00 debited"
    assert not amount_in_body("5,000.00", body)
    assert not amount_in_body("Rs 15,000.0", "INR 15,000.00.5 weird")
    assert amount_in_body("15000", body)


# --- sender trust -------------------------------------------------------------


@pytest.mark.parametrize(
    "domain",
    [
        "hdfcbank.net",
        "alerts.hdfcbank.net",
        "hdfcbank.bank.in",
        "icici.bank.in",
        "icicibank.com",
        "axis.bank.in",
        "sbi.co.in",
        "sbicard.com",
        "kotak.com",
        "utkarsh.bank",
        "indiapost.gov.in",
        "ippbonline.com",
        "mailer.idfcfirstbank.com",
    ],
)
def test_bank_domains_and_their_subdomains_are_banks(domain):
    assert sender_class(domain) == "bank"


@pytest.mark.parametrize(
    "domain",
    [
        None,
        "",
        "hdfcbank.net.evil.com",
        "evilhdfcbank.net",
        "sendgrid.net",
        "amazonses.com",
        "bank.in",
        "gmail.com",
    ],
)
def test_lookalikes_esps_and_missing_dkim_are_not_banks(domain):
    assert sender_class(domain) != "bank"


@pytest.mark.parametrize(
    "domain",
    ["zerodha.com", "groww.in", "vestedfinance.com", "camsonline.com", "kfintech.com"],
)
def test_investment_senders_are_their_own_class(domain):
    assert sender_class(domain) == "investment"


def test_allowlists_are_single_constants_without_overlap():
    assert not set(BANK_DKIM_DOMAINS) & set(INVESTMENT_DKIM_DOMAINS)


def test_institution_names_come_from_the_trusted_domain():
    assert institution_for_domain("hdfcbank.net") == "HDFC Bank"
    assert institution_for_domain("alerts.hdfcbank.bank.in") == "HDFC Bank"
    assert institution_for_domain("icici.bank.in") == "ICICI Bank"
    assert institution_for_domain("sbicard.com") == "SBI Card"
    assert institution_for_domain("ippbonline.com") == "India Post Payments Bank"
    assert institution_for_domain("zerodha.com") == "Zerodha"
    assert institution_for_domain("unknown.example") is None


# The DKIM domains actually seen in the owner's mailbox (first 136 backfilled
# messages, 16 Nov 2026): every one classifies as expected.
REAL_SENDERS = {
    "bank": (
        "hdfcbank.bank.in",
        "mailers.hdfcbank.bank.in",  # promos/updates: trusted sender, the kind keeps them out
        "updates.hdfcbank.bank.in",
        "icici.bank.in",
        "custcomm.icici.bank.in",
        "alerts.sbi.bank.in",
        "hsbc.com",  # signs custcomm./notification.hsbc.bank.in mail: not From-aligned
        "custcomm.hsbc.bank.in",
        "notification.hsbc.bank.in",
    ),
    "investment": (
        "vestedfinance.co",
        "alerts.vestedfinance.com",
        "email.vestedfinance.com",
        "groww.in",
        "digest.groww.in",
        "coindcx.com",
        "mail.coindcx.com",
        "nsdl.co.in",
        "nsdl.com",
    ),
    "merchant": (
        "swiggy.in",
        "zomato.com",
        "amazon.in",
        "amazonpay.in",
        "airtel.com",
        "mailer.airtel.com",
        "goindigo.in",
        "primevideo.com",
        "cred.club",  # pays card bills, but the bank/card alert is what books
        "bajajfinserv.in",  # a lender: its EMI mail never books on its own
    ),
    None: (
        "promomail.microsoft.com",
        "email.microsoft.com",
        "infoemails.microsoft.com",
        "mails.microsoft.com",
        "mg-d0.substack.com",
        "smartbuyoffers.co",
        "ncm14.com",  # proteantech's signer
    ),
}


@pytest.mark.parametrize(
    ("domain", "expected"),
    [(domain, klass) for klass, domains in REAL_SENDERS.items() for domain in domains],
)
def test_real_mailbox_senders_classify_as_expected(domain, expected):
    assert sender_class(domain) == expected


def test_hsbc_alerts_are_trusted_though_dkim_is_not_from_aligned():
    assert institution_for_domain("hsbc.com") == "HSBC"
    assert sender_class("hsbc.com") == "bank"
