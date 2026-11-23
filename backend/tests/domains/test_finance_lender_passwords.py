"""Loan report passwords derived from the Statement identity (#541 T12).

SYNTHETIC: the identity and the loan account below are invented. Every expected
password is written out by hand from the lender's documented format, so a test
fails if a builder drifts from what the lender says.
"""

from __future__ import annotations

from datetime import date
from io import BytesIO

import pytest
from pypdf import PdfWriter

from app.domains.finance.capture import cas_pdf
from app.domains.finance.capture.statement_patterns import (
    FALLBACK_MAX,
    FALLBACK_PATTERNS,
    LENDER_BY_INSTITUTION,
    LENDER_PATTERNS,
    Identity,
    candidates,
    issuer_for_institution,
    known_pattern_ids,
    lender_for_institution,
    loan_candidates,
    normalise_account,
)
from app.domains.finance.capture.trust import (
    BANK_DKIM_DOMAINS,
    LENDER_DKIM_DOMAINS,
    MERCHANT_DKIM_DOMAINS,
)

FIRST, LAST = "Zorblax", "Quillfeather"
DOB = date(1991, 3, 7)
PAN = "FAKEP1234X"  # synthetic  # pragma: allowlist secret
MOBILE = "9876501234"  # synthetic
ACCOUNT = "LAS-0098 7654 321"  # synthetic loan account number

IDENTITY = Identity(first_name=FIRST, last_name=LAST, date_of_birth=DOB, pan=PAN, mobile=MOBILE)


def _by_id(found: list[tuple[str, str]]) -> dict[str, str]:
    return dict(found)


# --- Lender tables ---------------------------------------------------------------


def test_bajaj_table_derives_its_documented_passwords_first():
    found = loan_candidates("bajaj", IDENTITY, account_ref=ACCOUNT)
    assert found[:3] == [
        ("bajaj_dob_ddmmyyyy", "07031991"),
        ("bajaj_mobile", "9876501234"),
        ("bajaj_dob_slashed", "07/03/1991"),
    ]


def test_icici_table_derives_name_ddmm_lower_and_the_account_number():
    found = loan_candidates("icici", IDENTITY, account_ref=ACCOUNT)
    assert found[:2] == [
        ("icici_loan_name4_ddmm_lower", "zorb0703"),
        ("icici_loan_account", "LAS00987654321"),
    ]


def test_axis_table_derives_name_ddmm_upper():
    assert loan_candidates("axis", IDENTITY)[0] == ("axis_loan_name4_ddmm_upper", "ZORB0703")


def test_every_lender_table_yields_a_candidate_for_a_full_identity():
    for lender, table in LENDER_PATTERNS.items():
        found = _by_id(loan_candidates(lender, IDENTITY, account_ref=ACCOUNT))
        assert any(pattern.id in found for pattern in table), lender


def test_lender_table_comes_before_the_fallback_and_duplicates_keep_the_lender_id():
    found = loan_candidates("icici", IDENTITY, account_ref=ACCOUNT)
    ids = [pattern_id for pattern_id, _ in found]
    lender_ids = {pattern.id for pattern in LENDER_PATTERNS["icici"]}
    first_fallback = next(i for i, pattern_id in enumerate(ids) if pattern_id not in lender_ids)
    assert all(pattern_id in lender_ids for pattern_id in ids[:first_fallback])
    assert all(pattern_id not in lender_ids for pattern_id in ids[first_fallback:])
    # "zorb0703" is in both the ICICI table and the fallback: tried once, as ICICI's.
    assert [password for _, password in found].count("zorb0703") == 1
    assert "loan_name4_ddmm_lower" not in ids
    assert "loan_account" not in ids


def test_a_remembered_pattern_is_tried_first():
    found = loan_candidates("bajaj", IDENTITY, account_ref=ACCOUNT, remembered="loan_pan_upper")
    assert found[0] == ("loan_pan_upper", PAN)


# --- Fallback --------------------------------------------------------------------


def test_fallback_derives_the_common_formats_for_an_unknown_lender():
    found = _by_id(loan_candidates(None, IDENTITY, account_ref=ACCOUNT))
    assert found == {
        "loan_dob_ddmmyyyy": "07031991",
        "loan_pan_upper": "FAKEP1234X",
        "loan_name4_ddmm_upper": "ZORB0703",
        "loan_name4_ddmm_lower": "zorb0703",
        "loan_mobile": "9876501234",
        "loan_account": "LAS00987654321",
        "loan_account_last4": "4321",
        "loan_dob_mobile4": "070319911234",
        "loan_name4_yyyy_upper": "ZORB1991",
        "loan_name5_ddmmyyyy_upper": "ZORBL07031991",
        "loan_pan_lower": "fakep1234x",
        "loan_account_last5": "54321",
        "loan_account_last6": "654321",
    }


def test_a_lender_with_no_table_uses_the_fallback_only():
    assert lender_for_institution("Tata Capital") == "tata_capital"
    assert loan_candidates("tata_capital", IDENTITY) == loan_candidates(None, IDENTITY)


def test_fallback_is_bounded_and_deduplicated():
    assert len(FALLBACK_PATTERNS) <= FALLBACK_MAX
    assert len({pattern.id for pattern in FALLBACK_PATTERNS}) == len(FALLBACK_PATTERNS)
    for lender in [None, *LENDER_PATTERNS]:
        found = loan_candidates(lender, IDENTITY, account_ref=ACCOUNT)
        passwords = [password for _, password in found]
        assert len(passwords) == len(set(passwords))
        assert len(found) <= FALLBACK_MAX + len(LENDER_PATTERNS.get(lender or "", ()))


# --- Missing inputs never make a partial password ----------------------------------


def test_missing_identity_fields_yield_no_candidate_never_a_partial_string():
    name_only = Identity(first_name=FIRST)
    assert loan_candidates("bajaj", name_only) == []
    dob_only = Identity(date_of_birth=DOB)
    assert _by_id(loan_candidates(None, dob_only)) == {"loan_dob_ddmmyyyy": "07031991"}
    assert _by_id(loan_candidates("bajaj", dob_only)) == {
        "bajaj_dob_ddmmyyyy": "07031991",
        "bajaj_dob_slashed": "07/03/1991",
    }
    short_name = Identity(first_name="Al", date_of_birth=DOB)  # 2 letters, no last name
    assert not any("al" in pw.lower() for _, pw in loan_candidates("icici", short_name))
    assert loan_candidates(None, None) == []
    assert loan_candidates(None, Identity(pan="NOTAPAN")) == []
    assert loan_candidates(None, Identity(mobile="12345")) == []


def test_without_an_account_number_the_account_patterns_are_silent():
    found = _by_id(loan_candidates("icici", IDENTITY))
    assert not any("account" in pattern_id for pattern_id in found)


def test_a_masked_account_gives_its_last_digits_but_no_full_number():
    account = normalise_account("XXXXXX7654321")
    assert account is not None and account.full is None and account.digits == "7654321"
    found = _by_id(loan_candidates(None, None, account_ref="XXXXXX7654321"))
    assert found == {
        "loan_account_last4": "4321",
        "loan_account_last5": "54321",
        "loan_account_last6": "654321",
    }
    assert normalise_account("") is None and normalise_account("XXXX") is None
    # A four-digit account is its own last four: tried once.
    assert loan_candidates(None, None, account_ref="1234") == [("loan_account", "1234")]


# --- Institutions and ids ----------------------------------------------------------


def test_lender_institutions_match_the_dkim_names_trust_uses():
    trusted = (
        set(BANK_DKIM_DOMAINS.values())
        | set(MERCHANT_DKIM_DOMAINS.values())
        | set(LENDER_DKIM_DOMAINS.values())
    )
    assert lender_for_institution("Bajaj Finserv") == "bajaj"
    assert lender_for_institution("HDFC Bank") == "hdfc"
    for institution in ("Bajaj Finserv", "HDFC Bank", "ICICI Bank", "SBI", "Axis Bank"):
        assert institution in trusted
        assert institution in LENDER_BY_INSTITUTION
    assert lender_for_institution(None) is None
    assert lender_for_institution("Nobody") is None


def test_known_pattern_ids_cover_lender_and_fallback_patterns():
    ids = known_pattern_ids()
    assert {"bajaj_dob_ddmmyyyy", "loan_pan_upper", "hdfc_name4_ddmm_upper"} <= ids
    assert all(len(pattern_id) <= 40 for pattern_id in ids)  # statement_pattern_id column


# --- Card callers unchanged ----------------------------------------------------------


def test_card_candidates_are_unchanged():
    identity = Identity(first_name=FIRST, last_name=LAST, date_of_birth=DOB, pan=PAN)
    assert candidates("hdfc", identity, last4s=("1234",)) == [
        ("hdfc_name4_ddmm_upper", "ZORB0703"),
        ("hdfc_name4_card4_upper", "ZORB1234"),
        ("hdfc_card4_ddmm", "12340703"),
        ("hdfc_dob_ddmmyyyy", "07031991"),
        ("hdfc_pan_upper", "FAKEP1234X"),
    ]
    assert candidates("icici", identity)[0] == ("icici_name4_ddmm_lower", "zorb0703")
    # A lender is never a card issuer: card capture does not start reading its mail.
    assert issuer_for_institution("Bajaj Finserv") is None
    assert issuer_for_institution("HDFC Bank") == "hdfc"


def test_identity_repr_hides_everything():
    shown = repr(IDENTITY) + str(IDENTITY) + repr(normalise_account(ACCOUNT))
    for secret in (FIRST, LAST, "1991", PAN, MOBILE, "7654321", "LAS"):
        assert secret not in shown


# --- A real encrypted PDF opens through the derived list ------------------------------


def _locked_pdf(password: str) -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt(password)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize(
    ("lender", "password", "expected_id"),
    [
        ("bajaj", "9876501234", "bajaj_mobile"),
        ("icici", "LAS00987654321", "icici_loan_account"),
        ("sbi", "ZORBL07031991", "loan_name5_ddmmyyyy_upper"),
    ],
)
def test_a_locked_pdf_opens_with_the_derived_candidates(lender, password, expected_id):
    data = _locked_pdf(password)
    with pytest.raises(cas_pdf.PdfPasswordRequired):
        cas_pdf.open_statement(data, [])
    tries = loan_candidates(lender, IDENTITY, account_ref=ACCOUNT)
    pdf = cas_pdf.open_statement(data, tries)
    assert pdf.encrypted and pdf.opened_with == expected_id
    assert expected_id in known_pattern_ids()
