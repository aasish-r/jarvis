"""The Bill value ledger's pure arithmetic (#520)."""

from datetime import date

import pytest

from app.domains.finance import bill_value as bv

START = date(2026, 1, 1)  # exclusive
THROUGH = date(2026, 12, 31)
RULE = {"kind": "percent_off", "rate": 0.10, "payee_match_key": "pantaloons"}


def ledger(**kwargs):
    return bv.bill_value_ledger(
        cycle_start=START, through=THROUGH, payments=kwargs.pop("payments", []), **kwargs
    )


def test_an_empty_bill_has_nothing_back_and_no_last_used():
    result = ledger(payments=[])
    assert (result.paid_minor, result.got_back_minor, result.net_minor) == (0, 0, 0)
    assert result.last_used_on is None


def test_rule_saving_is_amount_over_one_minus_rate_minus_amount():
    assert bv.rule_saving(RULE, 90_000) == 10_000
    assert bv.rule_saving({**RULE, "rate": 0.5}, 50_000) == 50_000


def test_a_rule_derives_a_saving_per_matching_expense():
    result = ledger(
        payments=[],
        rule=RULE,
        rule_rows=[
            bv.RuleRow("a", date(2026, 3, 1), 90_000),
            bv.RuleRow("b", date(2026, 5, 1), 45_000),
        ],
    )
    assert result.saved_minor == 15_000
    assert result.earned_minor == 0
    assert result.last_used_on == date(2026, 5, 1)


def test_a_refund_takes_its_saving_back_and_never_goes_negative():
    rows = [
        bv.RuleRow("a", date(2026, 3, 1), 90_000),
        bv.RuleRow("r", date(2026, 3, 9), 90_000, sign=-1),
    ]
    assert ledger(rule=RULE, rule_rows=rows).saved_minor == 0
    assert ledger(rule=RULE, rule_rows=rows[1:]).saved_minor == 0


def test_cashback_is_earned():
    result = ledger(cashback=[bv.CashbackRow("c", date(2026, 6, 1), 25_000)])
    assert result.earned_minor == 25_000
    assert result.got_back_minor == 25_000
    assert result.last_used_on == date(2026, 6, 1)


def test_net_is_got_back_minus_paid():
    result = ledger(
        payments=[1_000_00],
        cashback=[bv.CashbackRow("c", date(2026, 6, 1), 25_000)],
        manual=[bv.Entry("saved", 90_000, date(2026, 7, 1), "t")],
    )
    assert result.paid_minor == 100_000
    assert result.got_back_minor == 115_000
    assert result.net_minor == 15_000


def test_a_manual_link_is_kept_and_a_derived_one_for_the_same_expense_is_dropped():
    manual = [bv.Entry("saved", 7_000, date(2026, 3, 1), "a")]
    result = ledger(
        manual=manual,
        rule=RULE,
        rule_rows=[
            bv.RuleRow("a", date(2026, 3, 1), 90_000),
            bv.RuleRow("b", date(2026, 4, 1), 90_000),
        ],
    )
    assert result.saved_minor == 7_000 + 10_000  # "a" by hand, "b" by rule: no double count
    cash = ledger(
        manual=[bv.Entry("earned", 20_000, date(2026, 6, 1), "c")],
        cashback=[bv.CashbackRow("c", date(2026, 6, 1), 25_000)],
    )
    assert cash.earned_minor == 20_000


def test_a_manual_link_with_no_expense_counts_and_never_dedupes():
    result = ledger(
        manual=[
            bv.Entry("earned", 100, date(2026, 2, 1)),
            bv.Entry("earned", 200, date(2026, 2, 2)),
        ]
    )
    assert result.earned_minor == 300


def test_cycle_boundaries_start_is_exclusive_and_through_inclusive():
    result = ledger(
        rule=RULE,
        rule_rows=[
            bv.RuleRow("before", START, 90_000),  # the previous cycle's day
            bv.RuleRow("first", date(2026, 1, 2), 90_000),
            bv.RuleRow("last", THROUGH, 90_000),
            bv.RuleRow("after", date(2027, 1, 1), 90_000),
        ],
        manual=[bv.Entry("saved", 5, START), bv.Entry("saved", 7, THROUGH)],
        cashback=[bv.CashbackRow("c0", START, 9), bv.CashbackRow("c1", THROUGH, 11)],
    )
    assert result.saved_minor == 20_000 + 7
    assert result.earned_minor == 11
    assert result.last_used_on == THROUGH


def test_seams_take_statement_cashback_and_fees():
    result = ledger(
        payments=[50_000],
        cashback=[bv.CashbackRow("c", date(2026, 6, 1), 25_000)],
        extra_earned=[
            bv.Entry("earned", 4_000, date(2026, 6, 2), "s1", derived=True),
        ],
        extra_paid=[11_800],
    )
    assert result.paid_minor == 61_800
    assert result.earned_minor == 25_000 + 4_000


def test_extra_entries_dedupe_against_manual_links():
    result = ledger(
        manual=[bv.Entry("earned", 1_000, date(2026, 6, 1), "s1")],
        extra_earned=[bv.Entry("earned", 4_000, date(2026, 6, 2), "s1", derived=True)],
    )
    assert result.earned_minor == 1_000


@pytest.mark.parametrize(
    "rule",
    [
        {"kind": "flat", "rate": 0.1, "payee_match_key": "pantaloons"},
        {"kind": "percent_off", "rate": 0, "payee_match_key": "pantaloons"},
        {"kind": "percent_off", "rate": 0.95, "payee_match_key": "pantaloons"},
        {"kind": "percent_off", "rate": "x", "payee_match_key": "pantaloons"},
        {"kind": "percent_off", "rate": 0.1, "payee_match_key": "ab"},
    ],
)
def test_clean_benefit_rule_refuses_the_unusable(rule):
    with pytest.raises(ValueError):
        bv.clean_benefit_rule(rule)


def test_clean_benefit_rule_normalises_and_empty_clears():
    assert bv.clean_benefit_rule({**RULE, "payee_match_key": " Pantaloons "}) == RULE
    assert bv.clean_benefit_rule({}) is None
    assert bv.clean_benefit_rule(None) is None


def test_clean_benefit_rule_takes_the_payee_in_words():
    rule = bv.clean_benefit_rule({"kind": "percent_off", "rate": 0.1, "payee": "Pantaloons"})
    assert rule == RULE
