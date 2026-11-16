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
        ("UPI-AMAZON PAY-9215676766@apl", "amazon pay"),
        ("ref 412345678901 Uber India", "uber"),
        ("  Paradise   Biryani  ", "paradise biryani"),
        ("7-Eleven", "7 eleven"),
        # Truncated corporate suffixes and more gateway prefixes. Only legal-form
        # words are stripped, so "Company" stays part of the name.
        ("RSP*BLINK COMMERCE PVT", "blink commerce"),
        ("ZEPTO MARKETPLACE PRIV", "zepto marketplace"),
        ("Zepto Marketplace Private Limit", "zepto marketplace"),
        ("BLINK COMMERCE PVT LT", "blink commerce"),
        ("Agoda Company PTE LTD", "agoda company"),
        ("Acme Advisors LLP", "acme advisors"),
        ("AM*Uber Trip", "uber trip"),
        ("IND*Swiggy", "swiggy"),
    ],
)
def test_payee_match_key_folds_noise(raw, key):
    assert payee_match_key(raw) == key


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        # A lone VPA's local part *is* the merchant identity: digits included,
        # so two QR merchants on one aggregator never share a rule.
        ("paytm.d92533186@pty", "paytm d92533186"),
        ("paytm.d11111111@pty", "paytm d11111111"),
        ("Q123456789@ybl", "q123456789"),
        ("paytmqr281005050101abc@paytm", "paytmqr281005050101abc"),
        ("VPA rajesh.k123@ybl", "rajesh k123"),
        ("UPI/rajesh.k123@ybl", "rajesh k123"),
        ("swiggy@okhdfc", "swiggy"),
    ],
)
def test_a_lone_vpa_keys_on_its_whole_local_part(raw, key):
    assert payee_match_key(raw) == key


def test_qr_merchants_on_one_aggregator_stay_distinct():
    assert payee_match_key("paytm.d92533186@pty") != payee_match_key("paytm.d11111111@pty")


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "9215676766",
        "9215676766@ybl",
        "91-9215676766@paytm",
        "@ybl",
        "RAZ*",
        "Hyderabad",
        # Aggregator stubs and too-short keys identify nobody.
        "Paytm",
        "PAYTM D",
        "paytmqr@paytm",
        "BharatPe",
        "bharatpe merchant",
        "PhonePe QR",
        "Q",
        "ab",
    ],
)
def test_payee_match_key_is_none_when_nothing_identifying_is_left(raw):
    assert payee_match_key(raw) is None


def test_distinct_payees_stay_distinct():
    assert payee_match_key("Swiggy") != payee_match_key("Swiggy Instamart")
    assert payee_match_key("Uber") != payee_match_key("Uber Eats")


def test_tags_keep_non_ascii_letters():
    assert normalize_tags(["Café Run", "హైదరాబాద్ ట్రిప్", "दिल्ली यात्रा", "CAFÉ_run"]) == [
        "café-run",
        "హైదరాబాద్-ట్రిప్",
        "दिल्ली-यात्रा",
    ]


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
    assert normalize_place("Vizag (AP)") == "Visakhapatnam"
    assert normalize_place("   ") is None
    assert normalize_place(None) is None
