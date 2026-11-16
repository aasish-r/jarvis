"""Places: gazetteer aliases, FASTag plazas and the evidence check (#361).

All text here is synthetic (written for the tests, not a real statement).
"""

import pytest

from app.domains.finance import places
from app.domains.finance.capture.extraction import EmailExtraction
from app.domains.finance.normalize import normalize_place


@pytest.mark.parametrize(
    ("raw", "city"),
    [
        ("Vizag", "Visakhapatnam"),
        ("VISAKHAPATNAM", "Visakhapatnam"),
        ("Vishakhapatnam, AP", "Visakhapatnam"),
        ("Bangalore", "Bengaluru"),
        ("BENGALURU IN", "Bengaluru"),
        ("Gurgaon", "Gurugram"),
        ("Bombay", "Mumbai"),
        ("Secunderabad", "Hyderabad"),
        ("hyderabad telangana", "Hyderabad"),
        ("Delhi", "New Delhi"),
        ("Trivandrum", "Thiruvananthapuram"),
    ],
)
def test_aliases_resolve_to_one_city(raw, city):
    assert places.canonical_city(raw) == city
    assert normalize_place(raw) == city


def test_unknown_text_is_not_a_city_and_normalize_keeps_it_plain():
    assert places.canonical_city("Narnia") is None
    assert normalize_place("NARNIA") == "Narnia"


@pytest.mark.parametrize(
    ("raw", "city", "state"),
    [
        ("Kovvuru", "Rajahmundry", "Andhra Pradesh"),
        ("KOVVURU TOLL PLAZA", "Rajahmundry", "Andhra Pradesh"),
        ("Koralaphad", "Nalgonda", "Telangana"),
        ("SingarenipalliTollPlaza", "Visakhapatnam", "Andhra Pradesh"),
        ("MarripalemTollPlaza", "Visakhapatnam", "Andhra Pradesh"),
        ("Toll Plaza Vempadu FASTag", "Tadepalligudem", "Andhra Pradesh"),
    ],
)
def test_plaza_maps_to_its_nearest_city(raw, city, state):
    info = places.resolve(raw)
    assert (info.city, info.state) == (city, state)
    assert info.plaza is not None


def test_unknown_plaza_keeps_its_own_name_with_unknown_region():
    info = places.resolve("Zzyzx Toll Plaza")
    assert info.city == "Zzyzx"
    assert info.state is None
    assert info.known is False
    assert normalize_place("Zzyzx Toll Plaza") == "Zzyzx"


def test_trip_name_uses_the_short_form():
    assert places.trip_name("Visakhapatnam") == "vizag"
    assert places.trip_name("Goa") == "goa"
    assert places.trip_name("Navi Mumbai") == "navi-mumbai"


def _extraction(place):
    return EmailExtraction(kind="transaction", place=place)


def test_place_kept_when_the_email_states_it():
    text = "Rs 450 spent on your card at PARADISE, VISAKHAPATNAM on 12-Nov"
    assert places.ground_place(_extraction("Visakhapatnam"), text).place == "Visakhapatnam"


def test_alias_in_the_email_grounds_the_canonical_city():
    text = "Rs 450 spent at HOTEL SEA VIEW VIZAG"
    assert places.ground_place(_extraction("Visakhapatnam"), text).place == "Visakhapatnam"


def test_place_dropped_when_not_in_the_email_text():
    text = "Rs 450 spent on your card at PARADISE on 12-Nov"
    assert places.ground_place(_extraction("Visakhapatnam"), text).place is None


def test_plaza_grounded_only_by_the_plaza_not_the_inferred_city():
    text = "FASTag: Rs 135 paid at KovvuruTollPlaza"
    assert places.ground_place(_extraction("Kovvuru"), text).place == "Kovvuru"
    # The model inferred the nearest city; the email never says it.
    assert places.ground_place(_extraction("Rajahmundry"), text).place is None


def test_whole_word_only():
    assert not places.in_evidence("Pune", "Thanks Puneet for the order")
