"""CAS text → holdings, and encrypted PDF → text (#359).

The parser is pure and deterministic: every holding must prove
units x price = value from the statement's own columns. Fixtures are synthetic
(``finance_cas_fixtures``); the PDF cases build a real AES-256 encrypted PDF in
the test with pypdf.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.domains.finance.capture import cas, cas_import, cas_pdf
from app.domains.finance.capture.cas_parser import isin_valid, parse_cas_text, parse_date
from tests.domains import finance_cas_fixtures as fx


def _rows(parsed):
    return [
        (h.name, h.isin, h.kind, format(h.units, "f"), h.value_minor, h.account_ref)
        for h in parsed.holdings
    ]


def test_nsdl_ecas_reads_every_demat_and_folio_holding():
    parsed = parse_cas_text(fx.NSDL_ECAS)
    assert parsed.is_cas and parsed.layout == "depository"
    assert parsed.as_of == date(2026, 10, 31)
    assert parsed.unparsed == 0
    assert _rows(parsed) == fx.NSDL_EXPECTED
    # The statement's own totals agree with what was read.
    assert sum(h.value_minor for h in parsed.holdings) == 72_783_375


def test_cams_cas_reads_closing_balances_and_skips_redeemed_schemes():
    parsed = parse_cas_text(fx.CAMS_CAS)
    assert parsed.is_cas and parsed.layout == "rta"
    assert parsed.as_of == date(2026, 10, 31)
    assert parsed.unparsed == 0
    assert _rows(parsed) == fx.CAMS_EXPECTED  # Franklin (0 units) is not a holding
    hdfc = parsed.holdings[0]
    assert hdfc.price == Decimal("1850.2345")


def test_cost_columns_never_pass_for_market_value():
    # units x average cost = total cost is consistent too; the value must be the
    # column right after the price, so the later (NAV, value) pair wins.
    parsed = parse_cas_text(fx.NSDL_ECAS)
    hdfc = next(h for h in parsed.holdings if h.isin == "INF179K01VC4")
    assert hdfc.value_minor == 19_002_278  # not the 1,79,996.99 cost


def test_a_row_whose_numbers_do_not_agree_is_left_out_and_counted():
    text = fx.NSDL_ECAS.replace("25 0 0 25 2,850.50 71,262.50", "25 0 0 25 2,850.50 99,999.00")
    parsed = parse_cas_text(text)
    assert "INE002A01018" not in {h.isin for h in parsed.holdings}
    assert parsed.unparsed == 1
    assert len(parsed.holdings) == len(fx.NSDL_EXPECTED) - 1


def test_an_isin_with_a_bad_check_digit_is_never_a_holding():
    assert isin_valid("INE002A01018")
    assert not isin_valid("INE002A01019")
    text = fx.NSDL_ECAS.replace("INE009A01021", "INE009A01022")
    parsed = parse_cas_text(text)
    assert "INE009A01022" not in {h.isin for h in parsed.holdings}
    assert parsed.unparsed == 1


def test_cams_scheme_that_does_not_agree_is_unparsed():
    text = fx.CAMS_CAS.replace("INR 1,55,964.47", "INR 9,55,964.47")
    parsed = parse_cas_text(text)
    assert [h.isin for h in parsed.holdings] == ["INF179K01VC4"]
    assert parsed.unparsed == 1


def test_text_that_is_not_a_cas_reads_as_not_a_cas():
    assert not parse_cas_text("Your account statement for October\nINE002A01018 10 2 20").is_cas
    assert not parse_cas_text("").is_cas


def test_cdsl_bo_id_and_folio_numbers_become_account_refs():
    parsed = parse_cas_text(fx.NSDL_ECAS)
    refs = {h.isin: h.account_ref for h in parsed.holdings}
    assert refs["INE040A01034"] == "1208160000000001"
    assert refs["INF179K01VC4"] == "12345678/12"
    # The CAMS folio "12345678 / 12" normalises to the same ref.
    assert parse_cas_text(fx.CAMS_CAS).holdings[0].account_ref == "12345678/12"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("31-Oct-2026", date(2026, 10, 31)),
        ("31 Oct 2026", date(2026, 10, 31)),
        ("31/10/2026", date(2026, 10, 31)),
        ("31-October-2026", date(2026, 10, 31)),
        ("not a date", None),
    ],
)
def test_statement_dates(text, expected):
    assert parse_date(text) == expected


def test_period_end_dates_a_statement_without_an_as_on_line():
    text = "Consolidated Account Statement\n01-Sep-2026 To 30-Sep-2026\n"
    assert parse_cas_text(text).as_of == date(2026, 9, 30)


# --- Senders ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("domain", "kind"),
    [
        ("nsdl.co.in", "nsdl"),
        ("eservices.nsdl.com", "nsdl"),
        ("cdslstatement.com", "cdsl"),
        ("cdslindia.com", "cdsl"),
        ("camsonline.com", "cams"),
        ("kfintech.com", "kfintech"),
        ("mfcentral.com", "cams"),
        ("npscra.nsdl.co.in", None),
        ("nsdl.co.in.evil.com", None),
        ("evilnsdl.co.in", None),
        ("hdfcbank.net", None),
        (None, None),
    ],
)
def test_cas_allowlist(domain, kind):
    assert cas.cas_kind_for_domain(domain) == kind


def test_scopes_pair_depositories_and_registrars():
    assert cas.scope_of("nsdl") == cas.scope_of("cdsl") == "depository"
    assert cas.scope_of("cams") == cas.scope_of("kfintech") == "rta"


# --- Encrypted PDF ------------------------------------------------------------


def test_encrypted_pdf_opens_with_the_pan_and_parses_across_page_breaks():
    pdf = fx.make_pdf(fx.NSDL_ECAS, password=fx.PAN, lines_per_page=40)
    assert fx.NSDL_ECAS.encode()[:40] not in pdf  # really encrypted
    # An owner typing the PAN in lower case (or with spaces) still opens it.
    candidates = cas_import.password_candidates("depository", {"depository": f" {fx.PAN.lower()} "})
    opened = cas_pdf.open_statement(pdf, candidates)
    assert (opened.encrypted, opened.opened_with) == (True, "depository")
    text = opened.text
    parsed = parse_cas_text(text)
    assert _rows(parsed) == fx.NSDL_EXPECTED
    assert parsed.unparsed == 0


def test_cams_pdf_with_its_own_password():
    pdf = fx.make_pdf(fx.CAMS_CAS, password="Asha@2026")
    assert _rows(parse_cas_text(cas_pdf.statement_text(pdf, "Asha@2026"))) == fx.CAMS_EXPECTED


def test_wrong_password_is_a_state_not_a_crash():
    pdf = fx.make_pdf(fx.NSDL_ECAS, password=fx.PAN)
    with pytest.raises(cas_pdf.PdfWrongPassword):
        cas_pdf.statement_text(pdf, "WRONG1234X")


def test_missing_password_is_a_state_not_a_crash():
    pdf = fx.make_pdf(fx.NSDL_ECAS, password=fx.PAN)
    with pytest.raises(cas_pdf.PdfPasswordRequired):
        cas_pdf.statement_text(pdf, None)


def test_unencrypted_pdf_needs_no_password():
    pdf = fx.make_pdf(fx.CAMS_CAS)
    assert "Consolidated Account Statement" in cas_pdf.statement_text(pdf, None)


@pytest.mark.parametrize("data", [b"", b"not a pdf at all", b"%PDF-1.7\n garbage"])
def test_garbage_is_unreadable(data):
    with pytest.raises(cas_pdf.PdfUnreadable):
        cas_pdf.statement_text(data, "x")


def test_oversized_pdf_is_refused_before_parsing(monkeypatch):
    monkeypatch.setattr(cas_pdf, "MAX_PDF_BYTES", 100)
    with pytest.raises(cas_pdf.PdfUnreadable):
        cas_pdf.statement_text(fx.make_pdf(fx.CAMS_CAS), None)
