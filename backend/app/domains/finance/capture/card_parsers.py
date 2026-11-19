"""Credit-card statement text -> facts, per issuer (#528). Pure: no I/O, no model.

The text is what ``cas_pdf.open_statement`` read out of an opened PDF in memory.
A deterministic reader per issuer (HDFC, ICICI) pulls the facts the owner cares
about: the statement period, total and minimum due, the fee lines (annual or
renewal fee, late fee, GST), the cashback credited and the reward-points balance.

**Code proves every number.** An amount is kept only when it is a rupee figure the
text states (``amounts.money_figures``) and, for the due amounts, when the pair is
coherent (minimum due never above total due). A fee or cashback line is a
transaction row with a date, a description and an amount; cashback is a credit
(``Cr``) whose wording passes the same test as an alert's (``cashback.says_cashback``),
so offers and promo lines never count. A statement with no provable total due and
period is not read at all, and nothing is guessed.

No model sees this text, and the parsers never keep or return any of it beyond the
figures. If a model is ever asked to read a statement, only text passed through
``untrusted()`` may reach it, never the identity or a password.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from app.domains.finance.capture import amounts, cashback

ISSUERS = ("hdfc", "icici")

_FLAGS = re.IGNORECASE
_MONTHS = {
    name: index
    for index, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}
# One money figure as a statement prints it: an optional currency mark (or the
# glyph a rupee sign decays to), grouped digits and exactly two decimals.
_MONEY = r"(?:Rs\.?\s*|INR\s*|C\s?)?(?P<num>\d{1,3}(?:,\d{2,3})*\.\d{2}|\d+\.\d{2})"
_MONEY_RE = re.compile(r"(?<![\w.,])" + _MONEY + r"(?![\d,])", _FLAGS)
_DATE = (
    r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
    r"|\d{1,2}[ -][A-Za-z]{3,9},?[ -]\d{4}"
    r"|[A-Za-z]{3,9}\.? \d{1,2},? \d{4})"
)
_DATE_RE = re.compile(_DATE)
# A transaction row: date, optional serial, description, optional reward-points
# column, amount, optional Cr/Dr flag.
_LINE_RE = re.compile(
    r"^\s*(?P<date>" + _DATE + r")\s+(?:\d{6,}\s+)?(?P<desc>.+?)\s+(?:-?\d{1,7}\s+)?"
    r"(?:Rs\.?\s*|C\s?)?(?P<amt>\d{1,3}(?:,\d{2,3})*\.\d{2}|\d+\.\d{2})\s*(?P<flag>Cr|Dr)?\.?\s*$",
    _FLAGS,
)
_ANNUAL_RE = re.compile(r"\b(?:annual|renewal|joining|membership)\s+fees?\b", _FLAGS)
_LATE_RE = re.compile(r"\blate\s+(?:payment\s+)?(?:fees?|charges?)\b", _FLAGS)
_GST_RE = re.compile(r"\b(?:i|c|s)?gst\b", _FLAGS)
_REVERSAL_RE = re.compile(r"\brevers(?:al|ed)\b|\bwaive[dr]?\b|\brefund(?:ed)?\b", _FLAGS)
_LAST4_RES = (
    re.compile(r"\b\d{4}[ -]?[\dXx*•]{2}[Xx*•]{2}[ -]?[Xx*•]{4}[ -]?(\d{4})\b"),
    re.compile(r"(?:ending(?:\s+with|\s+in)?|[Xx*•]{2,})[ :-]*(\d{4})\b", _FLAGS),
)
_POINTS_RES = (
    re.compile(
        r"closing\s+(?:reward\s+)?(?:points?\s+)?balance\W{0,6}(?P<n>\d[\d,]*)(?![\d,.]*\.\d)",
        _FLAGS,
    ),
    re.compile(
        r"(?:total|available)\s+(?:reward\s+)?points?(?:\s+balance)?\W{0,6}(?P<n>\d[\d,]*)(?![\d,.]*\.\d)",
        _FLAGS,
    ),
    re.compile(
        r"reward\s+points?\s+(?:balance|closing)\W{0,6}(?P<n>\d[\d,]*)(?![\d,.]*\.\d)", _FLAGS
    ),
)


@dataclass(frozen=True)
class Layout:
    """The labels one issuer prints. Regex alternatives, tried in order."""

    period: tuple[str, ...]
    statement_date: tuple[str, ...]
    due_date: tuple[str, ...]
    total_due: tuple[str, ...]
    min_due: tuple[str, ...]
    paired_header: str | None = None  # "Total Dues  Minimum Amount Due" over one value row


LAYOUTS: dict[str, Layout] = {
    "hdfc": Layout(
        period=(r"billing\s+period\W{0,3}",),
        statement_date=(r"statement\s+date\W{0,3}",),
        due_date=(r"payment\s+due\s+date\W{0,3}",),
        total_due=(r"total\s+(?:amount\s+)?dues?\b", r"total\s+amount\s+due\b"),
        min_due=(r"minimum\s+(?:amount\s+)?dues?\b",),
        paired_header=r"total\s+(?:amount\s+)?dues?\s+minimum\s+(?:amount\s+)?dues?",
    ),
    "icici": Layout(
        period=(r"statement\s+period\W{0,3}",),
        statement_date=(r"statement\s+date\W{0,3}",),
        due_date=(r"payment\s+due\s+date\W{0,3}", r"due\s+date\W{0,3}"),
        total_due=(r"total\s+amount\s+due\b", r"total\s+dues?\b"),
        min_due=(r"minimum\s+amount\s+due\b", r"minimum\s+dues?\b"),
    ),
}


@dataclass(frozen=True)
class StatementLine:
    kind: str  # annual_fee | late_fee | gst | cashback
    on: date | None
    amount_minor: int

    def as_json(self) -> dict:
        return {
            "kind": self.kind,
            "on": self.on.isoformat() if self.on else None,
            "amount_minor": self.amount_minor,
        }


@dataclass
class ParsedCardStatement:
    issuer: str
    period_start: date | None = None
    period_end: date | None = None
    due_on: date | None = None
    total_due_minor: int | None = None
    min_due_minor: int | None = None
    reward_points: int | None = None
    card_last4: str | None = None
    lines: list[StatementLine] = field(default_factory=list)

    @property
    def is_statement(self) -> bool:
        """Proven enough to keep: a total due and a cycle (its period end or date)."""
        return self.total_due_minor is not None and self.period_end is not None

    def total(self, kind: str) -> int:
        return sum(line.amount_minor for line in self.lines if line.kind == kind)


def parse_date(value: str | None) -> date | None:
    """``15/11/2026``, ``15-Nov-2026``, ``15 Nov, 2026`` or ``November 15, 2026``."""
    text = " ".join((value or "").replace(",", " ").split())
    match = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})", text)
    if match:
        day, month, year = (int(part) for part in match.groups())
        year += 2000 if year < 100 else 0
    else:
        match = re.fullmatch(r"(\d{1,2})[ -]([A-Za-z]{3,9})[ -](\d{4})", text)
        if match:
            day, month, year = int(match[1]), _MONTHS.get(match[2][:3].lower(), 0), int(match[3])
        else:
            match = re.fullmatch(r"([A-Za-z]{3,9})\.? (\d{1,2}) (\d{4})", text)
            if not match:
                return None
            day, month, year = int(match[2]), _MONTHS.get(match[1][:3].lower(), 0), int(match[3])
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _minor(number: str) -> int | None:
    return amounts.parse_amount_minor(number)


def _dates_after(text: str, label_res: tuple[str, ...], count: int = 1) -> list[date]:
    for label in label_res:
        for match in re.finditer(label, text, _FLAGS):
            window = text[match.end() : match.end() + 90]
            found = [parse_date(item) for item in _DATE_RE.findall(window)[:count]]
            if len(found) == count and all(found):
                return [item for item in found if item]
    return []


def _figures_after(text: str, start: int, count: int, window: int = 160) -> list[int]:
    out: list[int] = []
    for match in _MONEY_RE.finditer(text[start : start + window]):
        value = _minor(match.group("num"))
        if value is not None:
            out.append(value)
        if len(out) == count:
            break
    return out


def _labelled(text: str, label_res: tuple[str, ...]) -> int | None:
    for label in label_res:
        for match in re.finditer(label, text, _FLAGS):
            found = _figures_after(text, match.end(), 1, window=70)
            if found:
                return found[0]
    return None


def card_last4(*texts: str | None) -> str | None:
    """The card's last four digits from a masked number or "ending 1234", else ``None``."""
    for text in texts:
        for pattern in _LAST4_RES:
            match = pattern.search(text or "")
            if match:
                return match.group(1)
    return None


def _lines(text: str, stated: set[int]) -> list[StatementLine]:
    out: list[StatementLine] = []
    for raw in text.splitlines():
        match = _LINE_RE.match(raw)
        if match is None:
            continue
        amount = _minor(match["amt"])
        if not amount or amount not in stated:
            continue
        desc = " ".join(match["desc"].split())
        on = parse_date(match["date"])
        credit = (match["flag"] or "").lower() == "cr"
        kind = None
        if credit:
            # Cashback, a reward redemption or a fee reversal credited to the card.
            if cashback.says_cashback(f"{desc} credited"):
                kind = "cashback"
        elif _REVERSAL_RE.search(desc):
            kind = None
        elif _ANNUAL_RE.search(desc):
            kind = "annual_fee"
        elif _LATE_RE.search(desc):
            kind = "late_fee"
        elif _GST_RE.search(desc):
            kind = "gst"
        if kind:
            out.append(StatementLine(kind=kind, on=on, amount_minor=amount))
    return out


def _points(text: str) -> int | None:
    for pattern in _POINTS_RES:
        match = pattern.search(text)
        if match:
            try:
                return int(match["n"].replace(",", ""))
            except ValueError:
                continue
    return None


def parse_card_statement(issuer: str, raw_text: str) -> ParsedCardStatement:
    """Facts from one opened statement; ``is_statement`` is false when nothing proves out."""
    layout = LAYOUTS.get(issuer)
    parsed = ParsedCardStatement(issuer=issuer)
    if layout is None:
        return parsed
    text = amounts.normalize_text(raw_text)
    stated = {
        figure.value for figure in amounts.money_figures(text) if not figure.foreign
    }  # every rupee figure the statement states: the proof set

    period = _dates_after(text, layout.period, 2)
    if period:
        parsed.period_start, parsed.period_end = sorted(period)
    else:
        dated = _dates_after(text, layout.statement_date, 1)
        parsed.period_end = dated[0] if dated else None
    due = _dates_after(text, layout.due_date, 1)
    parsed.due_on = due[0] if due else None

    total = minimum = None
    if layout.paired_header:
        header = re.search(layout.paired_header, text, _FLAGS)
        if header:
            pair = _figures_after(text, header.end(), 2)
            if len(pair) == 2:
                total, minimum = pair
    if total is None:
        total = _labelled(text, layout.total_due)
        minimum = _labelled(text, layout.min_due)
    if total is not None and total in stated:
        parsed.total_due_minor = total
        # A minimum above the total is a misread: drop it rather than keep a lie.
        if minimum is not None and minimum in stated and minimum <= total:
            parsed.min_due_minor = minimum
    parsed.reward_points = _points(text)
    parsed.card_last4 = card_last4(text)
    parsed.lines = _lines(text, stated)
    return parsed
