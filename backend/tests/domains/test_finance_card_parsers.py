"""Card statement text -> facts, per issuer, and the password pattern table (#528)."""

from datetime import date

from app.domains.finance.capture import card_parsers, statement_patterns
from app.domains.finance.capture.statement_patterns import Identity
from tests.domains import finance_card_fixtures as fx

IDENTITY = Identity(
    first_name=fx.FAKE_FIRST,
    last_name=fx.FAKE_LAST,
    date_of_birth=fx.FAKE_DOB,
    pan=fx.FAKE_PAN,
    card_last4s=("1234",),
)


def test_hdfc_statement_facts():
    parsed = card_parsers.parse_card_statement("hdfc", fx.HDFC_STATEMENT)
    assert parsed.is_statement
    assert (parsed.period_start, parsed.period_end) == (date(2026, 10, 16), date(2026, 11, 15))
    assert parsed.due_on == date(2026, 12, 5)
    assert parsed.total_due_minor == 1_234_567
    assert parsed.min_due_minor == 61_700
    assert parsed.card_last4 == "1234"
    assert parsed.reward_points == 1450
    # The fee, the late fee, GST (both halves) and the cashback; nothing else:
    # the payment, the fee reversal credit and the promo line never count.
    assert parsed.total("annual_fee") == 250_000
    assert parsed.total("late_fee") == 50_000
    assert parsed.total("gst") == 45_000 + 4_500
    assert parsed.total("cashback") == 15_000 + 250_000  # cashback and the fee reversal


def test_icici_statement_facts():
    parsed = card_parsers.parse_card_statement("icici", fx.ICICI_STATEMENT)
    assert parsed.is_statement
    assert (parsed.period_start, parsed.period_end) == (date(2026, 10, 16), date(2026, 11, 15))
    assert parsed.due_on == date(2026, 12, 5)
    assert parsed.total_due_minor == 876_543
    assert parsed.min_due_minor == 44_000
    assert parsed.card_last4 == "1001"
    assert parsed.reward_points == 1042
    assert parsed.total("annual_fee") == 100_000
    assert parsed.total("gst") == 18_000
    assert parsed.total("cashback") == 15_000


def test_unproven_figures_are_dropped_not_guessed():
    # A minimum above the total is a misread: it is dropped, the total stands.
    text = fx.ICICI_STATEMENT.replace("Rs. 440.00", "Rs. 9,999.00")
    parsed = card_parsers.parse_card_statement("icici", text)
    assert parsed.total_due_minor == 876_543
    assert parsed.min_due_minor is None
    # No total due and period: not a statement at all.
    assert not card_parsers.parse_card_statement("hdfc", "Savings account statement").is_statement
    assert not card_parsers.parse_card_statement("axis", fx.HDFC_STATEMENT).is_statement


def test_offers_and_debits_never_become_cashback():
    text = fx.ICICI_STATEMENT + "14/11/2026 12345678906 EARN CASHBACK OFFER 0 75.00 CR\n"
    parsed = card_parsers.parse_card_statement("icici", text)
    assert parsed.total("cashback") == 15_000
    debit = fx.ICICI_STATEMENT + "14/11/2026 12345678907 CASHBACK ADJUSTMENT 0 60.00\n"
    assert card_parsers.parse_card_statement("icici", debit).total("cashback") == 15_000


def test_card_last4_from_subject_or_masked_number():
    assert card_parsers.card_last4("Statement for card ending 4321") == "4321"
    assert card_parsers.card_last4("HDFC Bank Credit Card XXXX5678 statement") == "5678"
    assert card_parsers.card_last4("4386 76XX XXXX 9012") == "9012"
    assert card_parsers.card_last4("no digits here", None) is None


def test_parse_date_shapes():
    assert card_parsers.parse_date("15/11/2026") == date(2026, 11, 15)
    assert card_parsers.parse_date("15-Nov-2026") == date(2026, 11, 15)
    assert card_parsers.parse_date("November 15, 2026") == date(2026, 11, 15)
    assert card_parsers.parse_date("31/02/2026") is None


# --- Password patterns ---------------------------------------------------------


def test_hdfc_and_icici_patterns_derive_the_documented_passwords():
    hdfc = dict(statement_patterns.candidates("hdfc", IDENTITY, last4s=("1234",)))
    assert hdfc["hdfc_name4_ddmm_upper"] == fx.HDFC_PASSWORD
    assert hdfc["hdfc_name4_card4_upper"] == "ZORB1234"
    assert hdfc["hdfc_card4_ddmm"] == "12340703"
    assert hdfc["hdfc_dob_ddmmyyyy"] == "07031991"
    icici = dict(statement_patterns.candidates("icici", IDENTITY, last4s=("1234",)))
    assert icici["icici_name4_ddmm_lower"] == fx.ICICI_PASSWORD
    assert dict(statement_patterns.candidates("cas", IDENTITY))["cas_pan_upper"] == fx.FAKE_PAN


def test_remembered_pattern_is_tried_first_and_missing_fields_skip_patterns():
    ordered = statement_patterns.candidates(
        "hdfc", IDENTITY, last4s=("1234",), remembered="hdfc_dob_ddmmyyyy"
    )
    assert ordered[0][0] == "hdfc_dob_ddmmyyyy"
    sparse = statement_patterns.candidates("hdfc", Identity(first_name="Zorblax"))
    assert sparse == []  # no DOB, no PAN, no card digits: nothing derivable
    short = Identity(first_name="Om", last_name="Rao", date_of_birth=fx.FAKE_DOB)
    assert statement_patterns.candidates("hdfc", short)[0][1] == "OMRA0703"


def test_identity_never_prints():
    assert fx.FAKE_PAN not in repr(IDENTITY) and fx.FAKE_PAN not in str(IDENTITY)
    assert fx.FAKE_FIRST not in repr(IDENTITY)
