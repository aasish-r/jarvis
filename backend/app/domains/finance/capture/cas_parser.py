"""CAS text → holdings, deterministically (#359). No model ever supplies a number.

A Consolidated Account Statement's text (``cas_pdf.statement_text``) is read in
two layouts:

* **Registrar CAS** (CAMS / KFintech / MF Central): per-folio blocks. A scheme
  line carries ``<code>-<scheme> - ISIN: <isin>``; the block's
  ``Closing Unit Balance``, ``NAV on <date>`` and ``Market Value on <date>``
  give units, NAV and value. The folio comes from the ``Folio No:`` line above.
* **Depository CAS** (NSDL e-CAS, CDSL CAS): table rows anchored on an ISIN, in
  sections (Equities, Mutual Funds, Bonds, Government Securities, Mutual Fund
  Folios) under a demat account header (``DP ID … Client ID …`` / ``BO ID``). A
  row that wraps onto the next line is joined.

**Every holding proves itself.** A row is kept only when its ISIN has a valid
check digit and ``units × price = value`` within :data:`TOLERANCE_PAISE` (or
:data:`TOLERANCE_RATIO` of the value) — for a table row, the price must be the
column right before the value, so a cost column (units × average cost = total
cost) never passes for the market value. A row that cannot prove itself is
counted in ``unparsed`` and left out; it never becomes a guessed number.

The statement's ``as_of`` is its valuation date ("as on", "Market Value on"),
else the end of its period. Pure: no database, no network, no logging of text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

HOLDING_KINDS = ("equity", "etf", "mutual_fund", "bond", "other")
TOLERANCE_PAISE = 100  # ₹1
TOLERANCE_RATIO = Decimal("0.002")
# A wrapped table row is joined with at most this many following lines.
MAX_CONTINUATION_LINES = 2

_CAS_RE = re.compile(r"consolidated\s+account\s+statement", re.IGNORECASE)
_ISIN_RE = re.compile(r"(?<![A-Z0-9])(IN[A-Z0-9]{9}\d)(?![A-Z0-9])")
_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_DATE = rf"(?:\d{{1,2}}[-/ ](?:{_MONTHS})[a-z]*[-/ ,]+\d{{4}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{4}})"
_AS_ON_RE = re.compile(rf"\bas\s+on\s*:?\s*({_DATE})", re.IGNORECASE)
_VALUE_ON_RE = re.compile(rf"market\s+value\s+on\s*:?\s*({_DATE})", re.IGNORECASE)
_PERIOD_RE = re.compile(rf"({_DATE})\s*(?:to|-)\s*({_DATE})", re.IGNORECASE)
_NUMBER_RE = re.compile(r"^(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?$")
_PLAIN_REF_RE = re.compile(r"^\d{7,}$")
_SLASH_REF_RE = re.compile(r"^[0-9A-Z]+/[0-9A-Z]+$")
_CODE_TOKEN_RE = re.compile(r"^(?=.*\d)(?=.*[A-Z])[A-Z0-9]{6,}$")
_CURRENCY_TOKENS = {"₹", "rs", "rs.", "inr", "`"}

# Registrar layout.
_FOLIO_RE = re.compile(r"folio\s*no\.?\s*[:\-]?\s*([0-9A-Z]+(?:\s*/\s*[0-9A-Z]+)?)", re.IGNORECASE)
_SCHEME_RE = re.compile(
    r"^(?P<name>.*?)\s*-?\s*ISIN\s*:\s*(?P<isin>IN[A-Z0-9]{9}\d)", re.IGNORECASE
)
_RTA_ISIN_RE = re.compile(r"ISIN\s*:\s*IN[A-Z0-9]{9}\d", re.IGNORECASE)
_SCHEME_CODE_RE = re.compile(r"^[A-Z0-9]{2,12}-(?=\S)")
_DEMAT_TAG_RE = re.compile(r"\((?:non[- ]?demat|demat)\)", re.IGNORECASE)
_MONEY = r"(?:INR|Rs\.?|₹)?\s*((?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)"
_CLOSING_RE = re.compile(
    r"closing\s+unit\s+balance\s*:?\s*((?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?)", re.IGNORECASE
)
_NAV_RE = re.compile(rf"\bNAV\s+on\s+{_DATE}\s*:?\s*{_MONEY}", re.IGNORECASE)
_MARKET_RE = re.compile(rf"market\s+value\s+on\s+{_DATE}\s*:?\s*{_MONEY}", re.IGNORECASE)

# Depository layout.
_DP_CLIENT_RE = re.compile(
    r"DP\s*ID\s*[:\-]?\s*(IN\d{6}|\d{8})\s*,?\s*Client\s*ID\s*[:\-]?\s*(\d{8})", re.IGNORECASE
)
_BO_ID_RE = re.compile(r"BO\s*ID\s*[:\-]?\s*(\d{16})", re.IGNORECASE)
_SECTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^mutual\s+fund\s+folios", re.IGNORECASE), "mf_folio"),
    (re.compile(r"^mutual\s+funds?\b", re.IGNORECASE), "demat_mf"),
    (re.compile(r"^(?:equities|equity\s+shares|equity)\b", re.IGNORECASE), "equity"),
    (re.compile(r"^preference\s+shares", re.IGNORECASE), "equity"),
    (
        re.compile(
            r"^(?:corporate\s+bonds|government\s+securities|bonds|debentures)", re.IGNORECASE
        ),
        "bond",
    ),
    (re.compile(r"^(?:nsdl|cdsl)\s+demat\s+account", re.IGNORECASE), "account"),
)
_ROW_STOP_RE = re.compile(r"^(?:sub\s*total|grand\s+total|total|notes?\b|isin\b)", re.IGNORECASE)
_PAGE_FURNITURE_RE = re.compile(r"^(?:page\s+\d+(?:\s+of\s+\d+)?|\d+\s*/\s*\d+)$", re.IGNORECASE)
_ETF_RE = re.compile(r"\bETF\b|\bBEES\b", re.IGNORECASE)
_BOND_RE = re.compile(r"\bSGB\b|sovereign\s+gold|\bNCDS?\b|debenture|\bbonds?\b", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedHolding:
    name: str
    isin: str
    kind: str
    units: Decimal
    price: Decimal | None
    value_minor: int
    account_ref: str | None = None


@dataclass(frozen=True)
class ParsedStatement:
    is_cas: bool
    layout: str | None = None  # "rta" | "depository"
    as_of: date | None = None
    holdings: tuple[ParsedHolding, ...] = ()
    unparsed: int = 0
    notes: tuple[str, ...] = field(default_factory=tuple)


# --- Small readers ------------------------------------------------------------


def isin_valid(isin: str) -> bool:
    """ISO 6166 check digit (Luhn over letters expanded to two digits)."""
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", isin):
        return False
    digits = "".join(str(int(char, 36)) for char in isin[:-1])
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 0:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return (10 - total % 10) % 10 == int(isin[-1])


def _decimal(token: str) -> Decimal | None:
    try:
        return Decimal(token.replace(",", ""))
    except InvalidOperation:
        return None


def _to_minor(value: Decimal) -> int:
    return int((value * 100).to_integral_value())


def _consistent(units: Decimal, price: Decimal, value: Decimal) -> bool:
    if units <= 0 or price <= 0 or value <= 0:
        return False
    gap = abs(units * price - value) * 100
    return gap <= TOLERANCE_PAISE or gap <= value * 100 * TOLERANCE_RATIO


def parse_date(text: str) -> date | None:
    cleaned = re.sub(r"[,\s]+", " ", text.strip()).replace("/", "-").replace(".", "-")
    cleaned = re.sub(r"(?<=\d) (?=[A-Za-z])|(?<=[A-Za-z]) (?=\d)", "-", cleaned)
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def statement_as_of(text: str) -> date | None:
    """The valuation date: "as on"/"Market Value on" (latest), else the period end."""
    stated = [parse_date(match) for match in _AS_ON_RE.findall(text)]
    stated += [parse_date(match) for match in _VALUE_ON_RE.findall(text)]
    found = [day for day in stated if day is not None]
    if found:
        return max(found)
    for start, end in _PERIOD_RE.findall(text):
        first, last = parse_date(start), parse_date(end)
        if first and last and first <= last:
            return last
    return None


def _kind_for(isin: str, name: str, section: str | None) -> str:
    if _ETF_RE.search(name):
        return "etf"
    if section in ("mf_folio", "demat_mf"):
        return "mutual_fund"  # a "Corporate Bond Fund" is still a fund
    if section == "bond" or _BOND_RE.search(name):
        return "bond"
    if section == "equity":
        return "equity"
    if isin.startswith("INF"):
        return "mutual_fund"
    if isin.startswith("INE"):
        return "equity"
    if isin[2].isdigit():
        return "bond"  # government securities and SGBs
    return "other"


def _clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", name).strip(" -:")
    return name[:200]


def _normalize_ref(ref: str) -> str:
    return re.sub(r"\s+", "", ref).upper()[:64]


# --- Registrar CAS (CAMS / KFintech) ------------------------------------------


def _parse_rta(text: str) -> tuple[list[ParsedHolding], int]:
    holdings: list[ParsedHolding] = []
    unparsed = 0
    lines = text.splitlines()
    folio: str | None = None
    for index, line in enumerate(lines):
        folio_match = _FOLIO_RE.search(line)
        if folio_match:
            folio = _normalize_ref(folio_match.group(1))
        scheme = _SCHEME_RE.search(line)
        if scheme is None:
            continue
        isin = scheme.group("isin").upper()
        name = _SCHEME_CODE_RE.sub("", scheme.group("name").strip())
        name = _clean_name(_DEMAT_TAG_RE.sub("", name))
        # The block runs to the next scheme or folio line.
        block: list[str] = []
        for following in lines[index + 1 :]:
            if _SCHEME_RE.search(following) or _FOLIO_RE.search(following):
                break
            block.append(following)
        window = " ".join(block)
        closing = _CLOSING_RE.search(window)
        nav = _NAV_RE.search(window)
        market = _MARKET_RE.search(window)
        if closing is None or market is None:
            unparsed += 1
            continue
        units = _decimal(closing.group(1))
        value = _decimal(market.group(1))
        price = _decimal(nav.group(1)) if nav else None
        if units is None or value is None:
            unparsed += 1
            continue
        if units == 0 and value == 0:
            continue  # a fully redeemed scheme: not a holding
        if not isin_valid(isin) or price is None or not _consistent(units, price, value):
            unparsed += 1
            continue
        holdings.append(
            ParsedHolding(
                name=name or isin,
                isin=isin,
                kind=_kind_for(isin, name, "mf_folio"),
                units=units,
                price=price,
                value_minor=_to_minor(value),
                account_ref=folio,
            )
        )
    return holdings, unparsed


# --- Depository CAS (NSDL / CDSL) ---------------------------------------------


def _section_of(line: str) -> str | None:
    stripped = line.strip()
    for pattern, section in _SECTIONS:
        if pattern.search(stripped):
            return section
    return None


def _split_row(tokens: list[str]) -> tuple[list[str], list[str], list[str]]:
    """(name tokens, reference tokens, number tokens) for one table row.

    The columns are the longest trailing run of numbers and references; the
    name is everything before it (so "SGB 2.50% 2031 SR-IV" keeps its 2031).
    """
    cut = len(tokens)
    while cut > 0:
        token = tokens[cut - 1]
        if _NUMBER_RE.match(token) or _PLAIN_REF_RE.match(token) or _SLASH_REF_RE.match(token):
            cut -= 1
            continue
        if token.lower() in _CURRENCY_TOKENS:
            cut -= 1
            continue
        break
    name_tokens = tokens[:cut]
    refs: list[str] = []
    numbers: list[str] = []
    for token in tokens[cut:]:
        if token.lower() in _CURRENCY_TOKENS:
            continue
        if _PLAIN_REF_RE.match(token) or _SLASH_REF_RE.match(token):
            refs.append(token)
        else:
            numbers.append(token)
    return name_tokens, refs, numbers


def _units_price_value(numbers: list[str]) -> tuple[Decimal, Decimal, Decimal] | None:
    """The latest (units, price, value) where price is the column before value."""
    values = [_decimal(token) for token in numbers]
    for last in range(len(values) - 1, 1, -1):
        value, price = values[last], values[last - 1]
        if value is None or price is None:
            continue
        for first in range(last - 1):
            units = values[first]
            if units is not None and _consistent(units, price, value):
                return units, price, value
    return None


def _read_row(row: str, section: str | None, account: str | None) -> ParsedHolding | None:
    match = _ISIN_RE.search(row)
    if match is None:
        return None
    isin = match.group(1)
    tokens = (row[: match.start()] + " " + row[match.end() :]).split()
    name_tokens, refs, numbers = _split_row(tokens)
    found = _units_price_value(numbers)
    if found is None:
        return None
    units, price, value = found
    if name_tokens and _CODE_TOKEN_RE.match(name_tokens[0]):
        name_tokens = name_tokens[1:]  # the exchange/UCC code column
    name = _clean_name(" ".join(name_tokens))
    account_ref = _normalize_ref(refs[0]) if refs else account
    return ParsedHolding(
        name=name or isin,
        isin=isin,
        kind=_kind_for(isin, name, section),
        units=units,
        price=price,
        value_minor=_to_minor(value),
        account_ref=account_ref,
    )


def _parse_depository(text: str) -> tuple[list[ParsedHolding], int]:
    holdings: list[ParsedHolding] = []
    unparsed = 0
    lines = [line.strip() for line in text.splitlines()]
    section: str | None = None
    account: str | None = None
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line:
            continue
        dp = _DP_CLIENT_RE.search(line)
        bo = _BO_ID_RE.search(line)
        if dp:
            account = f"{dp.group(1).upper()}-{dp.group(2)}"
        elif bo:
            account = bo.group(1)
        isin_match = _ISIN_RE.search(line)
        if isin_match is None:
            heading = _section_of(line)
            if heading == "account":
                section = None
                if not (dp or bo):
                    account = None
            elif heading == "mf_folio":
                section, account = heading, None
            elif heading is not None:
                section = heading
            continue
        if not isin_valid(isin_match.group(1)):
            unparsed += 1
            continue
        row = line
        holding = _read_row(row, section, account)
        extra = 0
        while holding is None and extra < MAX_CONTINUATION_LINES and index < len(lines):
            following = lines[index]
            if not following or _PAGE_FURNITURE_RE.match(following):
                index += 1  # a page break inside a wrapped row
                continue
            if _ISIN_RE.search(following) or _ROW_STOP_RE.match(following):
                break
            if _section_of(following) is not None:
                break
            row = f"{row} {following}"
            index += 1
            extra += 1
            holding = _read_row(row, section, account)
        if holding is None:
            unparsed += 1
            continue
        holdings.append(holding)
    return holdings, unparsed


# --- Entry point --------------------------------------------------------------


def _dedupe(holdings: list[ParsedHolding]) -> list[ParsedHolding]:
    seen: set[tuple[str, str | None, Decimal]] = set()
    kept: list[ParsedHolding] = []
    for holding in holdings:
        key = (holding.isin, holding.account_ref, holding.units)
        if key in seen:
            continue
        seen.add(key)
        kept.append(holding)
    return kept


def parse_cas_text(text: str) -> ParsedStatement:
    """Read one statement's text. ``is_cas`` is False for anything that is not a CAS."""
    if not text or not _CAS_RE.search(text):
        return ParsedStatement(is_cas=False)
    as_of = statement_as_of(text)
    if _CLOSING_RE.search(text) and _RTA_ISIN_RE.search(text):
        holdings, unparsed = _parse_rta(text)
        layout = "rta"
    else:
        holdings, unparsed = _parse_depository(text)
        layout = "depository"
    return ParsedStatement(
        is_cas=True,
        layout=layout,
        as_of=as_of,
        holdings=tuple(_dedupe(holdings)),
        unparsed=unparsed,
    )
