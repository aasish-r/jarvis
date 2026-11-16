"""Payee match keys, tags and places (#352).

``payee_match_key`` is the one normaliser every payee-rule writer and reader
uses (REST rules today; the email pipeline and "always for this payee" later),
so two spellings of the same payee must land on one key and two payees must not.
"""

import pytest

from app.domains.finance.normalize import normalize_place, normalize_tags, payee_match_key


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ("Swiggy", "swiggy"),
        ("SWIGGY", "swiggy"),
        ("swiggy@okhdfc", "swiggy"),
        ("UPI/swiggy.instamart@icici", "swiggy instamart"),
        ("RAZ*Swiggy", "swiggy"),
        ("RAZORPAY*SWIGGY BANGALORE", "swiggy"),
        ("PYU*Zomato", "zomato"),
        ("PAYU*ZOMATO LTD", "zomato"),
        ("swiggy_instamart", "swiggy instamart"),
        ("Swiggy Limited", "swiggy"),
        ("Sri Sita Rama Fuels Hyderabad", "sri sita rama fuels"),
        ("SRI SITA RAMA FUELS, HYDERABAD IN", "sri sita rama fuels"),
        ("Zerodha Broking Pvt Ltd", "zerodha broking"),
        ("VPA rajesh.k123@ybl", "rajesh k"),
        ("UPI-AMAZON PAY-9215676766@apl", "amazon pay"),
        ("ref 412345678901 Uber India", "uber"),
        ("  Paradise   Biryani  ", "paradise biryani"),
        ("7-Eleven", "7 eleven"),
    ],
)
def test_payee_match_key_folds_noise(raw, key):
    assert payee_match_key(raw) == key


@pytest.mark.parametrize("raw", [None, "", "   ", "9215676766", "@ybl", "RAZ*", "Hyderabad"])
def test_payee_match_key_is_none_when_nothing_identifying_is_left(raw):
    assert payee_match_key(raw) is None


def test_distinct_payees_stay_distinct():
    assert payee_match_key("Swiggy") != payee_match_key("Swiggy Instamart")
    assert payee_match_key("Uber") != payee_match_key("Uber Eats")


def test_normalize_tags_is_lower_kebab_deduped_and_capped():
    tags = normalize_tags(
        [
            "Vizag Trip",
            "vizag_trip",
            " CAR ",
            "",
            "a" * 60,
            "Work/Travel!",
            *[f"t{i}" for i in range(9)],
        ]
    )
    assert tags[:4] == ["vizag-trip", "car", "a" * 40, "work-travel"]
    assert len(tags) == 8
    assert all(len(tag) <= 40 for tag in tags)


def test_normalize_tags_accepts_none_and_drops_symbol_only_values():
    assert normalize_tags(None) == []
    assert normalize_tags(["!!!", "--", "   "]) == []


def test_normalize_place():
    assert normalize_place("  visakhapatnam ") == "Visakhapatnam"
    assert normalize_place("NEW DELHI") == "New Delhi"
    assert normalize_place("Vizag (AP)") == "Vizag (AP)"
    assert normalize_place("   ") is None
    assert normalize_place(None) is None
