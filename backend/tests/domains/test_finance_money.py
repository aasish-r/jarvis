"""Money display/conversion helpers (#326 review): formatting and unit parsing."""

from decimal import InvalidOperation

import pytest

from app.domains.finance.money import format_inr, rupees_to_minor


def test_format_inr_groups_rup_each_indian_way():
    assert format_inr(0) == "₹0"
    assert format_inr(100) == "₹1"
    assert format_inr(12956100) == "₹1,29,561"
    assert format_inr(123456700) == "₹12,34,567"


def test_format_inr_renders_paise_only_when_present():
    assert format_inr(19950) == "₹199.50"
    assert format_inr(123456789) == "₹12,34,567.89"
    assert format_inr(100, force_decimals=True) == "₹1.00"


def test_format_inr_renders_negative_money_honestly():
    assert format_inr(-7000000) == "-₹70,000"
    assert format_inr(-19950) == "-₹199.50"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (2400, 240000),
        (2400.5, 240050),
        ("2400", 240000),
        ("2,400.50", 240050),
        ("₹1,29,561", 12956100),
        (" 199.50 ", 19950),
        # Extra decimals are rounded half-up at the paise boundary, never
        # silently truncated into a float.
        ("1.234", 123),
    ],
)
def test_rupees_to_minor_accepts_real_world_amounts(value, expected):
    assert rupees_to_minor(value) == expected


@pytest.mark.parametrize("value", ["", "abc", "₹"])
def test_rupees_to_minor_rejects_invalid_amounts(value):
    with pytest.raises((InvalidOperation, ValueError)):
        rupees_to_minor(value)
