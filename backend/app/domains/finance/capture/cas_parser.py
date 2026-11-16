"""CAS text → holdings, deterministically (#359). No model ever supplies a number.

A Consolidated Account Statement's text (``cas_pdf.open_statement``) is read in
two layouts, tolerating the shapes real PDF text extraction produces — table
cells on their own lines, long names and trailing columns wrapped onto the next
line, a rupee sign glued to a number, a folio written ``1234 / 56``, and
headings whose spaces were lost (``MutualFundFolios(F)``):

* **Registrar CAS** (CAMS / KFintech / MF Central): per-folio blocks. A scheme
  line carries ``<code>-<scheme> - ISIN: <isin>`` (the ISIN may sit on the next
  line); the block's ``Closing Unit Balance``, ``NAV on <date>`` and
  ``Market Value on <date>`` give units, NAV and value. The folio comes from
  the ``Folio No:`` line above. A scheme with 0 closing units is redeemed and
  skipped, not counted as unparsed.
* **Depository CAS** (NSDL e-CAS, CDSL CAS): table rows anchored on an ISIN, in
  sections (Equities, Mutual Funds, Bonds, Government Securities, Mutual Fund
  Folios) under a demat account header (``DP ID … Client ID …`` / ``BO ID``).
  A row is everything from its ISIN to the next ISIN, total, heading or column
  header (at most :data:`MAX_CONTINUATION_LINES` more lines), read as one.

**Every holding proves itself.** A row is kept only when its ISIN has a valid
check digit and ``units × price = value`` within :data:`TOLERANCE_PAISE` (or
:data:`TOLERANCE_RATIO` of the value), with the price the column right before
the value and the latest such pair winning. Every numeric cell keeps its column
— a negative or bracketed profit/loss, ``NA``, ``--`` — so positions counted
from the end stay right. In the Mutual Fund Folios section, whose columns carry
average cost and total cost (units × average cost = total cost is consistent
too), the value must be the third column from the end when the row has seven or
more numeric columns, and never the third column overall. A row that cannot
prove itself is counted in ``unparsed`` and left out; it never becomes a guess.

Each row also leaves a :class:`RowTrace` (section, kind, token-class skeleton,
continuation lines) for ``tools cas-check`` — classes only, never text.

The statement's ``as_of`` is its valuation date ("as on", "Market Value on"),
else the end of its period. Pure: no database, no network, no logging of text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.domains.finance.models import HOLDING_KINDS

__all__ = ["HOLDING_KINDS", "ParsedHolding", "ParsedStatement", "RowTrace", "parse_cas_text"]

TOLERANCE_PAISE = 100  # ₹1
TOLERANCE_RATIO = Decimal("0.002")
# A row whose cells each sit on their own line spans a dozen lines; the next
# ISIN, total, heading or column header ends it well before this.
MAX_CONTINUATION_LINES = 16
# In the Mutual Fund Folios table the value is this far from the end
# (… NAV, Current Value, Unrealised P/L, Annualised Return).
MF_FOLIO_VALUE_FROM_END = 3
MF_FOLIO_FULL_COLUMNS = 7
SKELETON_MAX_TOKENS = 40

_CAS_RE = re.compile(r"consolidated\s*account\s*statement", re.IGNORECASE)
_PARTIAL_RE = re.compile(
    r"selected\s*(?:amcs?|funds?|schemes?|folios?)|specific\s*(?:amcs?|funds?|schemes?)",
    re.IGNORECASE,
)
_ISIN_RE = re.compile(r"(?<![A-Z0-9])(IN[A-Z0-9]{9}\d)(?![A-Z0-9])")
_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_DATE = rf"(?:\d{{1,2}}[-/ ](?:{_MONTHS})[a-z]*[-/ ,]+\d{{4}}|\d{{1,2}}[-/.]\d{{1,2}}[-/.]\d{{4}})"
_AS_ON_RE = re.compile(rf"\bas\s*on\s*:?\s*({_DATE})", re.IGNORECASE)
_VALUE_ON_RE = re.compile(rf"market\s*value\s*on\s*:?\s*({_DATE})", re.IGNORECASE)
_PERIOD_RE = re.compile(rf"({_DATE})\s*(?:to|-)\s*({_DATE})", re.IGNORECASE)

# Token classes.
_DIGITS = r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?"
_NUM_CELL_RE = re.compile(
    rf"^(?P<lead>-)?(?P<open>\()?(?:₹|rs\.?|inr|`)?(?P<inner>-)?(?P<num>{_DIGITS})(?P<close>\))?%?$",
    re.IGNORECASE,
)
_NA_RE = re.compile(r"^(?:n\.?a\.?|n/a|nil|-{1,2}|—|–)$", re.IGNORECASE)
_REF_RE = re.compile(r"^(?:\d{7,}|\d{4,}/[0-9A-Z]{1,6})$")
_CODE_TOKEN_RE = re.compile(r"^(?=.*\d)(?=.*[A-Z])[A-Z0-9]{6,}$")
_SYMBOL_TOKEN_RE = re.compile(r"^[A-Z0-9&\-]{2,20}$")
_CURRENCY_TOKENS = {"₹", "rs", "rs.", "inr", "`"}
_SPACED_FOLIO_RE = re.compile(r"(?<![\d/])(\d{4,})\s+/\s+([0-9A-Z]{1,6})\b")

# Registrar layout.
_FOLIO_RE = re.compile(
    r"folio\s*no\.?\s*[:\-]?\s*([0-9A-Z]+(?:\s*/\s*[0-9A-Z]+)?)(?![0-9A-Z])", re.IGNORECASE
)
_FOLIO_WORD_RE = re.compile(r"folio\s*no", re.IGNORECASE)
_SCHEME_RE = re.compile(
    r"^(?P<name>.*?)\s*-?\s*ISIN\s*:\s*(?P<isin>IN[A-Z0-9]{9}\d)", re.IGNORECASE
)
_RTA_ISIN_RE = re.compile(r"ISIN\s*:\s*IN[A-Z0-9]{9}\d", re.IGNORECASE)
_SCHEME_CODE_RE = re.compile(r"^[A-Z0-9]{2,12}-(?=\S)")
_DEMAT_TAG_RE = re.compile(r"\((?:non[- ]?demat|demat)\)", re.IGNORECASE)
_MONEY = rf"(?:INR|Rs\.?|₹)?\s*({_DIGITS})"
_CLOSING_RE = re.compile(rf"closing\s*unit\s*balance\s*:?\s*({_DIGITS})", re.IGNORECASE)
_NAV_RE = re.compile(rf"\bNAV\s*on\s*{_DATE}\s*:?\s*{_MONEY}", re.IGNORECASE)
_MARKET_RE = re.compile(rf"market\s*value\s*on\s*{_DATE}\s*:?\s*{_MONEY}", re.IGNORECASE)
_PORTFOLIO_SUMMARY_RE = re.compile(r"^portfolio\s*summary", re.IGNORECASE)

# Depository layout.
_DP_CLIENT_RE = re.compile(
    r"DP\s*ID\s*[:\-]?\s*(IN\d{6}|\d{8})\s*,?\s*Client\s*ID\s*[:\-]?\s*(\d{8})", re.IGNORECASE
)
_BO_ID_RE = re.compile(r"BO\s*ID\s*[:\-]?\s*(\d{16})", re.IGNORECASE)
_ACCOUNT_HINT_RE = re.compile(r"\b(?:DP|BO)\s*ID\b", re.IGNORECASE)
_SECTIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^mutual\s*fund\s*folios", re.IGNORECASE), "mf_folio"),
    (re.compile(r"^mutual\s*funds?(?![a-z])", re.IGNORECASE), "demat_mf"),
    (re.compile(r"^(?:equities|equity\s*shares|equity)(?![a-z])", re.IGNORECASE), "equity"),
    (re.compile(r"^preference\s*shares", re.IGNORECASE), "equity"),
    (
        re.compile(
            r"^(?:corporate\s*bonds|government\s*securities|bonds|debentures)", re.IGNORECASE
        ),
        "bond",
    ),
    (re.compile(r"^(?:nsdl|cdsl)\s*demat\s*account", re.IGNORECASE), "account"),
)
_ROW_STOP_RE = re.compile(
    r"^(?:sub\s*total|grand\s*total|total(?![a-z])|notes?(?![a-z])|isin(?![a-z0-9]))",
    re.IGNORECASE,
)
_GRAND_TOTAL_RE = re.compile(r"^grand\s*total(?![a-z])", re.IGNORECASE)
_TOTAL_RE = re.compile(r"^total(?![a-z])", re.IGNORECASE)
_PAGE_FURNITURE_RE = re.compile(
    r"^(?:page\s*\d+(?:\s*of\s*\d+)?|\d{1,3}\s*/\s*\d{1,3})$", re.IGNORECASE
)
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
    # "demat" (a demat account line) or "folio" (a non-demat mutual-fund folio).
    holding_form: str = "demat"


@dataclass(frozen=True)
class RowTrace:
    """What one ISIN row looked like, without its text (for ``cas-check``)."""

    section: str
    parsed: bool
    kind: str | None
    skeleton: str
    continuation_lines: int = 0
    has_account: bool = False
    redeemed: bool = False


@dataclass(frozen=True)
class ParsedStatement:
    is_cas: bool
    layout: str | None = None  # "rta" | "depository"
    as_of: date | None = None
    holdings: tuple[ParsedHolding, ...] = ()
    unparsed: int = 0
    # A consolidated statement for the whole PAN (not "selected AMCs").
    full: bool = True
    stated_total_minor: int | None = None
    isin_tokens: int = 0
    isin_valid: int = 0
    rows: tuple[RowTrace, ...] = ()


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


def normalize_ref(ref: str) -> str:
    return re.sub(r"\s+", "", ref).upper()[:64]


def folio_base(ref: str | None) -> str | None:
    """The folio number without its check suffix: "12345678/12" → "12345678"."""
    if not ref:
        return None
    return normalize_ref(ref).split("/", 1)[0].lstrip("0") or "0"


def _join_spaced_folios(text: str) -> str:
    return _SPACED_FOLIO_RE.sub(r"\1/\2", text)


# --- Tokens -------------------------------------------------------------------


@dataclass(frozen=True)
class _Token:
    cls: str  # W word | C code | R ref | N number | -N negative | X not available | $ currency
    text: str
    value: Decimal | None = None


def _classify(token: str) -> _Token:
    if token.lower() in _CURRENCY_TOKENS:
        return _Token("$", token)
    if _NA_RE.match(token):
        return _Token("X", token)
    if _REF_RE.match(token):
        return _Token("R", token)
    match = _NUM_CELL_RE.match(token)
    if match and bool(match.group("open")) == bool(match.group("close")):
        value = _decimal(match.group("num"))
        negative = bool(match.group("lead") or match.group("inner") or match.group("open"))
        if value is not None and negative:
            return _Token("-N", token, -value)
        return _Token("N", token, value)
    return _Token("W", token)


def _tokens(text: str) -> list[_Token]:
    tokens = [_classify(token) for token in text.split()]
    # A dash, or a short run of percentages and small whole numbers, between two
    # words is part of the name ("FUND - DIRECT", "SGB 2.50% 2031 SR-IV"), not a
    # column. A run with money-shaped numbers (grouped or with decimals) never is.
    index = 0
    while index < len(tokens):
        if tokens[index].cls not in ("N", "-N", "X"):
            index += 1
            continue
        end = index
        while end < len(tokens) and tokens[end].cls in ("N", "-N", "X", "$"):
            end += 1
        run = tokens[index:end]
        before = tokens[index - 1] if index > 0 else None
        after = tokens[end] if end < len(tokens) else None
        if (
            before is not None
            and after is not None
            and before.cls == after.cls == "W"
            and len(run) <= 3
            and all(_name_like(token) for token in run)
        ):
            for offset in range(index, end):
                tokens[offset] = _Token("W", tokens[offset].text)
        index = end
    return tokens


def _name_like(token: _Token) -> bool:
    text = token.text
    return token.cls == "X" or text.endswith("%") or (text.isdigit() and len(text) <= 4)


def _skeleton(tokens: list[_Token], *, lead: str = "I") -> str:
    classes = [lead, *(token.cls for token in tokens)]
    if len(classes) > SKELETON_MAX_TOKENS:
        classes = [*classes[: SKELETON_MAX_TOKENS - 1], "…"]
    return " ".join(classes)


# --- Registrar CAS (CAMS / KFintech) ------------------------------------------


def _parse_rta(lines: list[str]) -> tuple[list[ParsedHolding], list[RowTrace]]:
    holdings: list[ParsedHolding] = []
    traces: list[RowTrace] = []
    folio: str | None = None
    for index, line in enumerate(lines):
        folio_match = _FOLIO_RE.search(line)
        if folio_match is None and _FOLIO_WORD_RE.search(line) and index + 1 < len(lines):
            folio_match = _FOLIO_RE.search(f"{line} {lines[index + 1]}")
        if folio_match:
            folio = normalize_ref(folio_match.group(1))
        scheme = _SCHEME_RE.search(line)
        if scheme is None:
            continue
        isin = scheme.group("isin").upper()
        raw_name = scheme.group("name").strip()
        if len(raw_name) < 3:
            # The scheme name wrapped: the ISIN sits on the line below it.
            raw_name = next((p for p in reversed(lines[:index]) if p.strip()), "")
        name = _SCHEME_CODE_RE.sub("", raw_name.strip())
        name = _clean_name(_DEMAT_TAG_RE.sub("", name))
        # The block runs to the next scheme or folio line.
        block: list[str] = []
        for following in lines[index + 1 :]:
            if _SCHEME_RE.search(following) or _FOLIO_WORD_RE.search(following):
                break
            block.append(following)
        window = " ".join(block)
        closing = _CLOSING_RE.search(window)
        nav = _NAV_RE.search(window)
        market = _MARKET_RE.search(window)
        start = closing.start() if closing else 0
        skeleton = _skeleton(_tokens(window[start : start + 400]))
        base = {"section": "rta", "skeleton": skeleton, "has_account": folio is not None}
        units = _decimal(closing.group(1)) if closing else None
        if units is not None and units == 0:
            # A redeemed scheme: not a holding, and not a parse failure.
            traces.append(RowTrace(parsed=False, kind=None, redeemed=True, **base))
            continue
        value = _decimal(market.group(1)) if market else None
        price = _decimal(nav.group(1)) if nav else None
        if (
            units is None
            or value is None
            or price is None
            or not isin_valid(isin)
            or not _consistent(units, price, value)
        ):
            traces.append(RowTrace(parsed=False, kind=None, **base))
            continue
        kind = _kind_for(isin, name, "mf_folio")
        holdings.append(
            ParsedHolding(
                name=name or isin,
                isin=isin,
                kind=kind,
                units=units,
                price=price,
                value_minor=_to_minor(value),
                account_ref=folio,
                holding_form="folio",
            )
        )
        traces.append(RowTrace(parsed=True, kind=kind, **base))
    return holdings, traces


# --- Depository CAS (NSDL / CDSL) ---------------------------------------------


def _section_of(line: str) -> str | None:
    stripped = line.strip()
    for pattern, section in _SECTIONS:
        if pattern.search(stripped):
            return section
    return None


def _prove(
    numbers: list[_Token], section: str | None, *, cost_columns: bool
) -> tuple[Decimal, Decimal, Decimal] | None:
    """(units, price, value): the latest value whose price is the column before it."""
    values = [token.value for token in numbers]
    count = len(values)
    if section == "mf_folio" and cost_columns:
        if count >= MF_FOLIO_FULL_COLUMNS:
            lasts: list[int] = [count - MF_FOLIO_VALUE_FROM_END]
        else:
            # Units, average cost, total cost come first: the value is never
            # before the fifth numeric column.
            lasts = list(range(count - 1, 3, -1))
    else:
        lasts = list(range(count - 1, 1, -1))
    for last in lasts:
        value, price = values[last], values[last - 1]
        if value is None or price is None:
            continue
        for first in range(last - 1):
            units = values[first]
            if units is not None and _consistent(units, price, value):
                return units, price, value
    return None


def _read_row(
    row: str, section: str | None, account: str | None, *, symbol_column: bool, cost_columns: bool
) -> tuple[ParsedHolding | None, list[_Token]]:
    match = _ISIN_RE.search(row)
    if match is None:
        return None, []
    isin = match.group(1)
    tokens = _tokens(row[: match.start()] + " " + row[match.end() :])
    words = [token.text for token in tokens if token.cls == "W"]
    refs = [token.text for token in tokens if token.cls == "R"]
    numbers = [token for token in tokens if token.cls in ("N", "-N", "X")]
    found = _prove(numbers, section, cost_columns=cost_columns)
    if found is None:
        return None, tokens
    units, price, value = found
    if words and _CODE_TOKEN_RE.match(words[0]):
        words = words[1:]  # the UCC / exchange code column
    if len(words) > 1 and _SYMBOL_TOKEN_RE.match(words[0]):
        rest = "".join(words[1:]).upper()
        if symbol_column or rest.startswith(words[0].replace("&", "").replace("-", "")):
            words = words[1:]  # the stock symbol column
    name = _clean_name(" ".join(words))
    account_ref = normalize_ref(refs[0]) if refs else account
    return (
        ParsedHolding(
            name=name or isin,
            isin=isin,
            kind=_kind_for(isin, name, section),
            units=units,
            price=price,
            value_minor=_to_minor(value),
            account_ref=account_ref,
            holding_form="folio" if section == "mf_folio" else "demat",
        ),
        tokens,
    )


def _account_from(lines: list[str], index: int) -> str | None:
    window = " ".join(lines[index : index + 4])
    dp = _DP_CLIENT_RE.search(window)
    if dp:
        return f"{dp.group(1).upper()}-{dp.group(2)}"
    bo = _BO_ID_RE.search(window)
    return bo.group(1) if bo else None


def _ends_row(line: str) -> bool:
    return bool(
        _ISIN_RE.search(line)
        or _ROW_STOP_RE.match(line)
        or _section_of(line) is not None
        or _ACCOUNT_HINT_RE.search(line)
    )


def _parse_depository(lines: list[str]) -> tuple[list[ParsedHolding], list[RowTrace]]:
    holdings: list[ParsedHolding] = []
    traces: list[RowTrace] = []
    section: str | None = None
    account: str | None = None
    symbol_column = False
    # In the folio table, "strict" means its columns carry costs (the NSDL
    # layout); only a column header without them relaxes it.
    folio_strict = True
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line:
            continue
        if _ACCOUNT_HINT_RE.search(line):
            account = _account_from(lines, index - 1) or account
        isin_match = _ISIN_RE.search(line)
        if isin_match is None:
            heading = _section_of(line)
            if heading == "account":
                section, symbol_column = None, False
                if not _ACCOUNT_HINT_RE.search(line):
                    account = None
            elif heading == "mf_folio":
                section, account, symbol_column, folio_strict = heading, None, False, True
            elif heading is not None:
                section, symbol_column = heading, False
            elif re.match(r"^isin(?![a-z0-9])", line, re.IGNORECASE):
                # A column header: it names the columns this section's rows carry.
                symbol_column = symbol_column or bool(re.search(r"symbol", line, re.IGNORECASE))
                if section == "mf_folio":
                    folio_strict = bool(re.search(r"cost", line, re.IGNORECASE))
            elif section == "mf_folio" and re.search(r"cost", line, re.IGNORECASE):
                folio_strict = True  # a column header wrapped onto its own lines
            continue
        row_lines = [line]
        while index < len(lines) and len(row_lines) <= MAX_CONTINUATION_LINES:
            following = lines[index]
            if not following or _PAGE_FURNITURE_RE.match(following) or _CAS_RE.search(following):
                index += 1  # a page break inside a row
                continue
            if _ends_row(following):
                break
            row_lines.append(following)
            index += 1
        row = _join_spaced_folios(" ".join(row_lines))
        valid = isin_valid(isin_match.group(1))
        holding, tokens = (
            _read_row(row, section, account, symbol_column=symbol_column, cost_columns=folio_strict)
            if valid
            else (None, _tokens(row))
        )
        traces.append(
            RowTrace(
                section=section or "unknown",
                parsed=holding is not None,
                kind=holding.kind if holding else None,
                skeleton=_skeleton(tokens),
                continuation_lines=len(row_lines) - 1,
                has_account=bool(holding and holding.account_ref),
            )
        )
        if holding is not None:
            holdings.append(holding)
    return holdings, traces


# --- Totals -------------------------------------------------------------------


def _last_money(line: str) -> int | None:
    values = [t.value for t in _tokens(line) if t.cls == "N" and t.value is not None]
    return _to_minor(values[-1]) if values else None


def _stated_total(lines: list[str], layout: str) -> int | None:
    """The statement's own grand total (market value), for ``cas-check``."""
    if layout == "depository":
        found = None
        for index, line in enumerate(lines):
            if _GRAND_TOTAL_RE.match(line):
                window = " ".join(lines[index : index + 2]) if index + 1 < len(lines) else line
                found = _last_money(line) or _last_money(window) or found
        return found
    in_summary = False
    for line in lines:
        if _PORTFOLIO_SUMMARY_RE.match(line):
            in_summary = True
        elif in_summary and _TOTAL_RE.match(line):
            return _last_money(line)
    return None


# --- Entry point --------------------------------------------------------------


def _dedupe(holdings: list[ParsedHolding]) -> list[ParsedHolding]:
    seen: set[tuple[str, str | None, Decimal]] = set()
    kept: list[ParsedHolding] = []
    for holding in holdings:
        key = (holding.isin, folio_base(holding.account_ref), holding.units)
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
    lines = [line.strip() for line in text.splitlines()]
    if _CLOSING_RE.search(text) and _RTA_ISIN_RE.search(text):
        holdings, traces = _parse_rta(lines)
        layout = "rta"
    else:
        holdings, traces = _parse_depository(lines)
        layout = "depository"
    isins = _ISIN_RE.findall(text)
    return ParsedStatement(
        is_cas=True,
        layout=layout,
        as_of=as_of,
        holdings=tuple(_dedupe(holdings)),
        unparsed=sum(1 for trace in traces if not trace.parsed and not trace.redeemed),
        full=not _PARTIAL_RE.search(text),
        stated_total_minor=_stated_total(lines, layout),
        isin_tokens=len(isins),
        isin_valid=sum(1 for isin in isins if isin_valid(isin)),
        rows=tuple(traces),
    )
