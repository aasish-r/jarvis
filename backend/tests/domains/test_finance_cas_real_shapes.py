"""The CAS parser on the shapes real pypdf text has (#359 review probes).

Each case reproduces a probe against the first parser: a wrapped folio row
whose first line alone "proves" units x average cost = total cost, a fund in
loss with a negative / bracketed P/L or NA cells, rows whose cells each sit on
their own line, a glued rupee sign, spaced folios and headings that lost their
spaces. Fixtures are synthetic (``finance_cas_fixtures``), shaped like real
extraction output.
"""

import re

from app.domains.finance.capture import cas_import, cas_pdf
from app.domains.finance.capture.cas_parser import folio_base, parse_cas_text
from tests.domains import finance_cas_fixtures as fx


def _rows(parsed):
    return [
        (h.name, h.isin, h.kind, format(h.units, "f"), h.value_minor, h.account_ref)
        for h in parsed.holdings
    ]


def _value(parsed, isin):
    return next(h.value_minor for h in parsed.holdings if h.isin == isin)


def test_messy_nsdl_statement_reads_every_holding_and_matches_its_grand_total():
    parsed = parse_cas_text(fx.NSDL_MESSY)
    assert parsed.is_cas and parsed.layout == "depository"  # "ConsolidatedAccountStatement"
    assert parsed.unparsed == 0
    assert _rows(parsed) == fx.NSDL_MESSY_EXPECTED
    assert sum(h.value_minor for h in parsed.holdings) == fx.NSDL_MESSY_TOTAL
    assert parsed.stated_total_minor == fx.NSDL_MESSY_TOTAL


def test_a_wrapped_folio_row_never_stores_its_cost_as_its_value():
    # Line one alone is consistent: 102.702 x 1,752.6143 = 1,79,996.99 (cost).
    parsed = parse_cas_text(fx.NSDL_MESSY)
    assert _value(parsed, "INF179K01VC4") == 19_002_278  # not 17_999_699


def test_a_folio_row_with_only_cost_columns_is_unparsed_not_costed():
    row = (
        "INF179K01VC4 MFHDFC0123 HDFC FLEXI CAP FUND - DIRECT PLAN - GROWTH 12345678/12 "
        "102.702 1,752.6143 1,79,996.99 NA NA NA NA"
    )
    text = fx.NSDL_MESSY.replace(
        "INF179K01VC4 MFHDFC0123 HDFC FLEXI CAP FUND - DIRECT PLAN - GROWTH 12345678 / 12 "
        "102.702 1,752.6143 1,79,996.99\n1,850.2345 1,90,022.78 10,025.79 8.12",
        row,
    )
    parsed = parse_cas_text(text)
    assert "INF179K01VC4" not in {h.isin for h in parsed.holdings}
    assert parsed.unparsed == 1


def test_funds_in_loss_keep_their_negative_bracketed_and_na_columns():
    parsed = parse_cas_text(fx.NSDL_MESSY)
    assert _value(parsed, "INF846K01EW2") == 13_497_038  # -20,994.09 P/L, glued ₹
    assert _value(parsed, "INF879O01027") == 3_775_000  # (2,250.00) P/L, NA return


def test_one_cell_per_line_rows_are_joined_up_to_the_next_isin():
    parsed = parse_cas_text(fx.NSDL_MESSY)
    reliance = next(h for h in parsed.holdings if h.isin == "INE002A01018")
    assert (reliance.name, reliance.account_ref) == (
        "RELIANCE INDUSTRIES LIMITED",
        "IN303028-12345678",  # "DPID:IN303028ClientID:12345678"
    )
    mirae = next(h for h in parsed.holdings if h.isin == "INF769K01010")
    assert mirae.name == "MIRAE ASSET LARGE CAP FUND - DIRECT PLAN - GROWTH"
    assert mirae.account_ref == "7788990011/0"  # spaced, and not taken for "page 1 / 3"
    traces = {t.continuation_lines for t in parsed.rows if t.parsed}
    assert max(traces) >= 8


def test_spaced_folios_and_bo_ids_on_their_own_line():
    parsed = parse_cas_text(fx.NSDL_MESSY)
    refs = {h.isin: h.account_ref for h in parsed.holdings}
    assert refs["INF179K01VC4"] == "12345678/12"
    assert refs["INE040A01034"] == "1208160000000001"
    assert folio_base("12345678 / 12") == folio_base("12345678") == "12345678"


def test_the_stock_symbol_column_is_not_part_of_the_name():
    parsed = parse_cas_text(fx.NSDL_MESSY)
    assert next(h.name for h in parsed.holdings if h.isin == "INE040A01034") == (
        "HDFC BANK LIMITED"
    )


def test_holding_form_marks_folios_apart_from_demat_rows():
    parsed = parse_cas_text(fx.NSDL_MESSY)
    forms = {h.isin: h.holding_form for h in parsed.holdings}
    assert forms["INE002A01018"] == "demat"
    assert forms["INF179K01VC4"] == "folio"


def test_messy_cams_statement_reads_wrapped_schemes_and_skips_redeemed_ones():
    parsed = parse_cas_text(fx.CAMS_MESSY)
    assert parsed.is_cas and parsed.layout == "rta"
    assert _rows(parsed) == fx.CAMS_MESSY_EXPECTED
    # Franklin closes at 0 units with NA value: redeemed, not a parse failure.
    assert parsed.unparsed == 0
    assert [t.redeemed for t in parsed.rows] == [False, False, True]
    assert parsed.stated_total_minor == fx.CAMS_MESSY_TOTAL


def test_a_partial_statement_says_so():
    assert parse_cas_text(fx.NSDL_MESSY).full
    partial = fx.CAMS_MESSY.replace(
        "PORTFOLIO SUMMARY", "Statement for the selected AMCs\nPORTFOLIO SUMMARY"
    )
    assert not parse_cas_text(partial).full


def test_row_traces_carry_token_classes_never_text():
    parsed = parse_cas_text(fx.NSDL_MESSY)
    allowed = re.compile(r"^(?:I|W|C|R|N|-N|X|\$|…)$")
    for trace in parsed.rows:
        assert all(allowed.match(token) for token in trace.skeleton.split()), trace.skeleton
    axis = next(t for t in parsed.rows if t.skeleton.endswith("-N -N"))
    assert " R " in f" {axis.skeleton} "
    assert parsed.isin_tokens == parsed.isin_valid == 6


def test_messy_statement_round_trips_through_an_encrypted_pdf():
    pdf = fx.make_pdf(fx.NSDL_MESSY, password=fx.PAN, lines_per_page=25)
    candidates = cas_import.password_candidates("depository", {"depository": fx.PAN})
    parsed = parse_cas_text(cas_pdf.open_statement(pdf, candidates).text)
    assert _rows(parsed) == fx.NSDL_MESSY_EXPECTED


def test_password_candidates_try_this_scope_first_and_keep_rta_exact():
    loose = f" {fx.PAN.lower()} "
    passwords = {"depository": loose, "rta": " My Pass "}
    assert cas_import.password_candidates("rta", passwords) == [
        ("rta", " My Pass "),
        ("depository", loose),
        ("depository", loose.strip()),
        ("depository", fx.PAN),
    ]
    assert cas_import.password_candidates("depository", {}) == []


def test_holding_kinds_have_one_source_of_truth():
    from typing import get_args  # noqa: PLC0415

    from app.domains.finance import holdings  # noqa: PLC0415
    from app.domains.finance.capture import cas_parser  # noqa: PLC0415
    from app.domains.finance.models import HOLDING_KINDS  # noqa: PLC0415
    from app.domains.finance.schemas import HoldingKind  # noqa: PLC0415

    assert get_args(HoldingKind) == HOLDING_KINDS
    assert holdings.KIND_ORDER is HOLDING_KINDS
    assert cas_parser.HOLDING_KINDS is HOLDING_KINDS
