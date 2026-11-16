"""Deterministic merchant/Head helpers used by the shared capture core."""

from app.domains.finance.capture.candidate import normalize_merchant, suggest_head_name


def test_suggest_head_name_maps_known_merchants_only():
    assert suggest_head_name("SWIGGY ORDER") == "Dining"
    assert suggest_head_name("Bigbasket") == "Groceries"
    assert suggest_head_name("Unknown Shop") is None
    assert suggest_head_name(None) is None


def test_normalize_merchant_is_a_stable_matching_key():
    assert normalize_merchant("  Blue-Tokai  Café ") == "blue tokai caf"
    assert normalize_merchant(None) == ""
