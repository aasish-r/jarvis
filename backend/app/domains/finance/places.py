"""Places: the curated gazetteer, FASTag plazas and the evidence check (#361).

A **Place** is a city, never a coordinate. Everything here is a pure function over
one curated constant, so a new city or plaza is a one-line edit:

- ``CITIES``: canonical city -> (state, trip-tag name or None, aliases).
- ``PLAZAS``: FASTag toll plaza -> (nearest city, state). The nearest city is an
  approximation of where the owner is; a plaza that is not listed keeps its own
  name as the place with the region unknown.

Places are never invented. ``ground_place`` keeps an extracted place only when the
email text states it (or a known alias of it), the same parity as amounts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# canonical city -> (state, trip-tag short name, aliases). Aliases are matched as
# whole words, case-insensitively; "Secunderabad" is the Hyderabad metro.
CITIES: dict[str, tuple[str, str | None, tuple[str, ...]]] = {
    "Hyderabad": ("Telangana", None, ("Secunderabad", "Hyd", "Cyberabad", "Hitec City")),
    "Visakhapatnam": (
        "Andhra Pradesh",
        "vizag",
        ("Vizag", "Vishakhapatnam", "Visakapatnam", "Vishakapatnam", "Waltair"),
    ),
    "Bengaluru": ("Karnataka", None, ("Bangalore", "Bengalooru", "Blr")),
    "Mumbai": ("Maharashtra", None, ("Bombay",)),
    "New Delhi": ("Delhi", None, ("Delhi", "NCT of Delhi")),
    "Gurugram": ("Haryana", None, ("Gurgaon",)),
    "Noida": ("Uttar Pradesh", None, ("Greater Noida",)),
    "Chennai": ("Tamil Nadu", None, ("Madras",)),
    "Kolkata": ("West Bengal", None, ("Calcutta",)),
    "Pune": ("Maharashtra", None, ("Poona",)),
    "Ahmedabad": ("Gujarat", None, ()),
    "Surat": ("Gujarat", None, ()),
    "Vadodara": ("Gujarat", None, ("Baroda",)),
    "Jaipur": ("Rajasthan", None, ()),
    "Lucknow": ("Uttar Pradesh", None, ()),
    "Kanpur": ("Uttar Pradesh", None, ()),
    "Agra": ("Uttar Pradesh", None, ()),
    "Varanasi": ("Uttar Pradesh", None, ("Benares", "Banaras")),
    "Patna": ("Bihar", None, ()),
    "Bhubaneswar": ("Odisha", None, ()),
    "Ranchi": ("Jharkhand", None, ()),
    "Guwahati": ("Assam", None, ()),
    "Chandigarh": ("Chandigarh", None, ()),
    "Nagpur": ("Maharashtra", None, ()),
    "Nashik": ("Maharashtra", None, ("Nasik",)),
    "Kolhapur": ("Maharashtra", None, ()),
    "Karad": ("Maharashtra", None, ()),
    "Indore": ("Madhya Pradesh", None, ()),
    "Bhopal": ("Madhya Pradesh", None, ()),
    "Goa": ("Goa", None, ("Panaji", "Panjim", "Calangute", "Candolim")),
    "Kochi": ("Kerala", None, ("Cochin", "Ernakulam")),
    "Thiruvananthapuram": ("Kerala", "trivandrum", ("Trivandrum",)),
    "Coimbatore": ("Tamil Nadu", None, ("Kovai",)),
    "Madurai": ("Tamil Nadu", None, ()),
    "Mysuru": ("Karnataka", None, ("Mysore",)),
    "Mangaluru": ("Karnataka", None, ("Mangalore",)),
    "Hubballi": ("Karnataka", None, ("Hubli",)),
    "Belagavi": ("Karnataka", None, ("Belgaum",)),
    "Vijayawada": ("Andhra Pradesh", None, ("Bezawada",)),
    "Guntur": ("Andhra Pradesh", None, ()),
    "Tirupati": ("Andhra Pradesh", None, ()),
    "Rajahmundry": ("Andhra Pradesh", None, ("Rajamahendravaram", "Rajamundry")),
    "Kakinada": ("Andhra Pradesh", None, ()),
    "Eluru": ("Andhra Pradesh", None, ()),
    "Tadepalligudem": ("Andhra Pradesh", None, ()),
    "Nellore": ("Andhra Pradesh", None, ()),
    "Ongole": ("Andhra Pradesh", None, ()),
    "Kurnool": ("Andhra Pradesh", None, ()),
    "Anantapur": ("Andhra Pradesh", None, ("Anantapuram",)),
    "Srikakulam": ("Andhra Pradesh", None, ()),
    "Vizianagaram": ("Andhra Pradesh", None, ()),
    "Warangal": ("Telangana", None, ()),
    "Karimnagar": ("Telangana", None, ()),
    "Nizamabad": ("Telangana", None, ()),
    "Khammam": ("Telangana", None, ()),
    "Nalgonda": ("Telangana", None, ()),
    "Suryapet": ("Telangana", None, ()),
    "Hosur": ("Tamil Nadu", None, ()),
    "Krishnagiri": ("Tamil Nadu", None, ()),
}

# FASTag toll plaza -> (nearest city, state), on NH-44 (Hyderabad-Bengaluru),
# NH-65 (Hyderabad-Vijayawada), NH-16 (Chennai-Kolkata coast) and NH-48 (Bengaluru-
# Mumbai-Delhi). The nearest city is approximate by design: it says roughly where
# the owner was, and the trip name only counts non-toll spend when it can.
PLAZAS: dict[str, tuple[str, str]] = {
    # NH-16 coast, the Hyderabad-Vizag drive
    "Kovvuru": ("Rajahmundry", "Andhra Pradesh"),
    "Vempadu": ("Tadepalligudem", "Andhra Pradesh"),
    "Krishnavaram": ("Kakinada", "Andhra Pradesh"),
    "Singarenipalli": ("Visakhapatnam", "Andhra Pradesh"),
    "Marripalem": ("Visakhapatnam", "Andhra Pradesh"),
    "Gundugolanu": ("Eluru", "Andhra Pradesh"),
    "Chilakaluripet": ("Guntur", "Andhra Pradesh"),
    "Sullurpeta": ("Nellore", "Andhra Pradesh"),
    "Anakapalli": ("Visakhapatnam", "Andhra Pradesh"),
    # NH-65 Hyderabad-Vijayawada
    "Pantangi": ("Hyderabad", "Telangana"),
    "Koralaphad": ("Nalgonda", "Telangana"),
    "Korlapahad": ("Nalgonda", "Telangana"),
    "Chillakallu": ("Vijayawada", "Andhra Pradesh"),
    "Kesarapalli": ("Vijayawada", "Andhra Pradesh"),
    # NH-44 Hyderabad-Bengaluru
    "Thondapalli": ("Hyderabad", "Telangana"),
    "Pullur": ("Kurnool", "Andhra Pradesh"),
    "Penukonda": ("Anantapur", "Andhra Pradesh"),
    "Bagepalli": ("Bengaluru", "Karnataka"),
    "Nelamangala": ("Bengaluru", "Karnataka"),
    # NH-48 Bengaluru-Mumbai-Delhi
    "Kini": ("Kolhapur", "Maharashtra"),
    "Tasawade": ("Karad", "Maharashtra"),
    "Khed Shivapur": ("Pune", "Maharashtra"),
    "Kherki Daula": ("Gurugram", "Haryana"),
}

# Words that make a string a toll plaza name rather than a place.
_TOLL_WORDS = re.compile(r"(?:toll\s*plaza|tollplaza|toll|plaza|fastag)", re.IGNORECASE)


def _squash(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _word_pattern(term: str) -> re.Pattern[str]:
    parts = [re.escape(part) for part in term.lower().split()]
    # A plaza name may run into "TollPlaza" with no space ("SingarenipalliTollPlaza").
    return re.compile(r"(?<![a-z0-9])" + r"\s*".join(parts) + r"(?:(?![a-z0-9])|(?=toll|plaza))")


@dataclass(frozen=True)
class PlaceInfo:
    """A resolved place: the city to store, its state, and what it came from."""

    city: str
    state: str | None = None
    plaza: str | None = None  # the toll plaza the text named, when it did
    known: bool = True  # in the gazetteer or the plaza table


# term (lowercase) -> (kind, key), longest terms first so "new delhi" wins "delhi".
_TERMS: list[tuple[str, str, str]] = sorted(
    [
        *((city.lower(), "city", city) for city in CITIES),
        *(
            (alias.lower(), "city", city)
            for city, (_, _, aliases) in CITIES.items()
            for alias in aliases
        ),
        *((plaza.lower(), "plaza", plaza) for plaza in PLAZAS),
    ],
    key=lambda item: -len(item[0]),
)
_PATTERNS = [(_word_pattern(term), kind, key) for term, kind, key in _TERMS]
_SQUASHED = {_squash(term): (kind, key) for term, kind, key in _TERMS}


def _info(kind: str, key: str) -> PlaceInfo:
    if kind == "plaza":
        city, state = PLAZAS[key]
        return PlaceInfo(city=city, state=state, plaza=key)
    return PlaceInfo(city=key, state=CITIES[key][0])


def resolve(value: str | None) -> PlaceInfo | None:
    """The gazetteer's reading of ``value``, or ``None`` when nothing matches.

    ``"Vizag"`` and ``"VISAKHAPATNAM, AP"`` are Visakhapatnam; ``"Kovvuru Toll Plaza"``
    is the Kovvuru plaza (Rajahmundry). A toll plaza that is not listed resolves to
    its own name with the region unknown.
    """
    if not value or not value.strip():
        return None
    text = " ".join(value.split())
    hit = _SQUASHED.get(_squash(_TOLL_WORDS.sub(" ", text))) or _SQUASHED.get(_squash(text))
    if hit is not None:
        return _info(*hit)
    lowered = text.lower()
    for pattern, kind, key in _PATTERNS:
        if pattern.search(lowered):
            return _info(kind, key)
    if _TOLL_WORDS.search(text):
        name = " ".join(_TOLL_WORDS.sub(" ", text).split()).strip(" ,-")
        if name:
            return PlaceInfo(city=name.title()[:120], plaza=name.title(), known=False)
    return None


def canonical_city(value: str | None) -> str | None:
    """The stored place for ``value``: a gazetteer city, else ``None`` (unknown text)."""
    info = resolve(value)
    return info.city if info is not None else None


def trip_name(city: str) -> str:
    """The lower-kebab word a city goes by in a trip tag (``vizag``)."""
    short = CITIES.get(city, (None, None, ()))[1]
    return short or re.sub(r"[^a-z0-9]+", "-", city.lower()).strip("-")


def _evidence_terms(place: str, info: PlaceInfo | None) -> set[str]:
    terms = {" ".join(place.split()).lower()}
    stripped = " ".join(_TOLL_WORDS.sub(" ", place).split()).lower()
    if stripped:
        terms.add(stripped)
    if info is not None:
        if info.plaza is not None:
            terms.add(info.plaza.lower())
        else:
            _, _, aliases = CITIES.get(info.city, ("", None, ()))
            terms.add(info.city.lower())
            terms.update(alias.lower() for alias in aliases)
    return terms


def in_evidence(place: str | None, text: str) -> bool:
    """The email text states ``place`` (or a known alias of it) as a whole word."""
    if not place or not place.strip() or not text:
        return False
    lowered = text.lower()
    return any(
        _word_pattern(term).search(lowered)
        for term in _evidence_terms(place, resolve(place))
        if term
    )


def ground_place(extraction, text: str):
    """The extraction with its place dropped unless the email text states it."""
    place = getattr(extraction, "place", None)
    if place and not in_evidence(place, text):
        return extraction.model_copy(update={"place": None})
    return extraction
