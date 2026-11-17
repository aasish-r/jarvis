"""Rupee amounts as written in email, read in integer paise, and anchored (#354).

This is half of the trust boundary: the model *proposes* an amount string, and
code proves it from the evidence.

* :func:`parse_amount_minor` reads one amount under strict Indian
  (``1,23,456.78``) or Western (``123,456.78``) grouping — ``Rs.1,23,456.50``,
  ``Rs 500``, ``INR 1234.5``, ``₹ 2,000``, ``1,99,473.16``, ``Rs.500/-`` — and
  rejects malformed grouping (``12,345,67``, ``5,00``). Values are integers via
  :class:`~decimal.Decimal`; no float ever enters.
* :func:`money_figures` lists the money figures a body states: a number next to
  a currency marker (``Rs``/``INR``/``₹`` before, ``INR``/``/-``/``rupees``
  after) or written like money (grouped or with paise). A bare integer (the
  ``5000`` of "card ending 5000", a reference number) is never a figure; nor is a
  number followed by ``%``, ``x`` or ``points``. Foreign-currency figures
  (``USD 500.00``) are flagged and never count as rupees.
* :func:`anchor` ties each transaction verb (debited, spent, paid, credited,
  received, "transaction of", "for ₹…", …) to its **nearest** figure, and each
  balance word (bal, balance, avl, available) to its nearest figure. The gate
  uses it so that an email stating several amounts only proves the one a verb
  points at — an attacker-controlled merchant descriptor containing "INR 50000"
  proves nothing.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

DEBIT = "debit"
CREDIT = "credit"
NEUTRAL = "neutral"

_CURRENCY = r"(?:rs\.?|inr|₹)"
_FOREIGN = r"(?:usd|us\$|\$|eur|€|gbp|£|aed|sgd)"
# Strict grouping: Indian 1,23,456 (pairs then a final three) or Western
# 123,456 (threes); else a plain digit run. Then up to two decimals.
_GROUPED = r"(?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+)"
_NUMBER = rf"(?:{_GROUPED}|\d+)(?:\.\d{{1,2}})?"
_START = r"(?<!\d)(?<!\d,)(?<!\d\.)"
_END = r"(?!\d)(?!,\d)(?!\.\d)(?![^\W\d_])"

_ONE_AMOUNT_RE = re.compile(
    rf"^\s*(?:{_CURRENCY}\s*[:.]?\s*)?(?P<num>{_NUMBER})\s*(?:/-)?\s*(?:{_CURRENCY}|rupees)?\s*$",
    re.IGNORECASE,
)
_BODY_TOKEN_RE = re.compile(
    rf"(?:(?P<pre>{_CURRENCY}\s*[:.]?\s*)|(?P<fpre>{_FOREIGN}\s*))?{_START}(?P<num>{_NUMBER}){_END}"
    rf"(?:(?P<post>\s*(?:/-|inr\b|rupees\b))|(?P<fpost>\s*(?:usd|eur|gbp|aed|sgd)\b))?",
    re.IGNORECASE,
)
_NOT_MONEY_AFTER_RE = re.compile(r"\s*(?:%|x\b|points?\b|pts\b)", re.IGNORECASE)
_WHOLE_GROUPING_RE = re.compile(rf"^(?:{_GROUPED}|\d+)$")

# Each verb anchors its nearest figure within this many characters; a credit
# verb proves money came in only from closer than CREDIT_REACH.
_ANCHOR_REACH = 60
CREDIT_REACH = 40
_VERBS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"\b(?:debited|spent|paid|sent|withdrawn|charged)\b", re.I), DEBIT),
    (re.compile(r"\bdebit\b[^.\n]{0,40}?\bof\b", re.I), DEBIT),
    # A card charge in the issuer's words, only in the charge sentence itself:
    # "Thank you for using your HDFC Bank Credit Card ending 2210 for Rs.8,551.80
    # at …" (#354). A bare "Thank you for using your card" footer proves nothing.
    (
        re.compile(
            r"\busing your\b[^.\n]{0,50}?\bcard\b(?:\s+(?:ending|no\.?|number)?\s*[x*•\d]{2,16})?"
            rf"\s+for\b(?=\s*{_CURRENCY})",
            re.I,
        ),
        DEBIT,
    ),
    (re.compile(r"\b(?:credited|received|deposited|refunded)\b", re.I), CREDIT),
    (re.compile(r"\b(?:credit|deposit)\b[^.\n]{0,40}?\bof\b", re.I), CREDIT),
    # "A refund of Rs.500.00 has been processed to your card ending 2210."
    (re.compile(r"\brefund\s+of\b|\bprocessed\s+to\s+your\b", re.I), CREDIT),
    (re.compile(r"\bpayment\s+of\b", re.I), NEUTRAL),
    # "Your FASTag has been recharged with Rs.1,000.00": which figure, never which
    # way (a phone "recharged with ₹299" is spending).
    (re.compile(r"\b(?:recharged|topped\s+up|loaded)\s+(?:successfully\s+)?with\b", re.I), NEUTRAL),
    (re.compile(r"\b(?:txn|transaction|sip|payment)\b[^.\n]{0,40}?\bof\b", re.I), NEUTRAL),
    (re.compile(rf"\bfor\b(?=\s*{_CURRENCY})", re.I), NEUTRAL),
)
# Amount labels in table layouts ("Amount: Rs.1.00", "Txn Amt (INR): 500", "Rs.: 75")
# point at the transaction figure too, so a verb planted in a remark cell next to a
# second figure makes the email ambiguous instead of deciding it.
_LABELS: tuple[re.Pattern, ...] = (
    re.compile(
        r"\b(?:txn\s+|transaction\s+)?(?:amount|amt)\b(?:\s*\((?:inr|rs\.?|₹)\))?\s*[:\-]?",
        re.I,
    ),
    re.compile(r"\((?:inr|rs\.?|₹)\)\s*:", re.I),
    re.compile(r"\b(?:rs|inr)\.?\s*:", re.I),
)
# Words that explain a figure that is not the transaction: a balance, a limit,
# an outstanding or available amount.
_BALANCE_RE = re.compile(
    r"\b(?:bal|balance|avl|available|limit|outstanding|due|credit\s+limit|available\s+limit)\b",
    re.I,
)


# Invisible characters that can split or disguise a figure: zero-width, joiners,
# bidi embeddings/overrides/isolates, the BOM.
_INVISIBLE_RE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def normalize_text(text: str | None) -> str:
    """Text as money parsing reads it: NFKC, ASCII digits, no invisible controls.

    NFKC folds compatibility forms (full-width ``３，８８３``, ``Ｒｓ．``, the
    ``₨`` sign → ``Rs``); any other script's decimal digits become ASCII so one
    value has one spelling; zero-width and bidi controls are removed. Idempotent,
    and applied to the body the model reads and to the amount it returns alike.
    """
    folded = unicodedata.normalize("NFKC", _INVISIBLE_RE.sub("", text or ""))
    return "".join(
        str(unicodedata.digit(char))
        if char > "\x7f" and unicodedata.category(char) == "Nd"
        else char
        for char in folded
    )


def _to_minor(number: str) -> int | None:
    integer, _, fraction = number.partition(".")
    if not _WHOLE_GROUPING_RE.match(integer):
        return None
    try:
        value = Decimal(integer.replace(",", "") + ("." + fraction if fraction else ""))
    except InvalidOperation:
        return None
    return int(value * 100)


def parse_amount_minor(text: str | None) -> int | None:
    """One amount string → paise, or ``None`` when it is not exactly one amount."""
    if not text:
        return None
    match = _ONE_AMOUNT_RE.match(normalize_text(text))
    if match is None:
        return None
    return _to_minor(match.group("num"))


@dataclass(frozen=True)
class MoneyFigure:
    value: int
    start: int
    end: int
    foreign: bool = False


def money_figures(body: str) -> list[MoneyFigure]:
    """Every money figure the body states, in order (see the module docstring)."""
    figures: list[MoneyFigure] = []
    text = body or ""
    for match in _BODY_TOKEN_RE.finditer(text):
        number = match.group("num")
        if _NOT_MONEY_AFTER_RE.match(text, match.end("num")):
            continue
        foreign = bool(match.group("fpre")) or bool(match.group("fpost"))
        marked = bool(match.group("pre")) or bool(match.group("post"))
        if not (marked or foreign) and "," not in number and "." not in number:
            continue
        value = _to_minor(number)
        if value is not None:
            figures.append(MoneyFigure(value, match.start(), match.end(), foreign))
    return figures


def body_amounts(body: str) -> list[int]:
    """The non-zero rupee figures a (normalised) body states, in paise."""
    return [
        figure.value
        for figure in money_figures(normalize_text(body))
        if not figure.foreign and figure.value > 0
    ]


def amount_in_body(amount: str | None, body: str) -> bool:
    """True when ``amount`` parses and the body states the same rupee paise value."""
    value = parse_amount_minor(amount)
    if value is None or value <= 0:
        return False
    return value in body_amounts(body)


@dataclass(frozen=True)
class Anchor:
    """One verb or label pointing at one figure."""

    value: int
    direction: str  # debit | credit | neutral
    start: int
    end: int
    gap: int
    label: bool = False


@dataclass
class Anchoring:
    """Which figures the body's verbs, labels and balance words point at."""

    figures: set[int] = field(default_factory=set)  # distinct rupee figures
    anchors: list[Anchor] = field(default_factory=list)
    balance: set[int] = field(default_factory=set)  # figures a balance/limit word explains
    spans: list[tuple[int, int]] = field(default_factory=list)  # sender-written text

    @property
    def transaction(self) -> dict[int, set[str]]:
        """value -> directions of every verb or label pointing at it."""
        out: dict[int, set[str]] = {}
        for item in self.anchors:
            out.setdefault(item.value, set()).add(item.direction)
        return out

    @property
    def verbs(self) -> dict[int, set[str]]:
        """Like :attr:`transaction`, transaction verbs only (no amount labels)."""
        out: dict[int, set[str]] = {}
        for item in self.anchors:
            if not item.label:
                out.setdefault(item.value, set()).add(item.direction)
        return out

    def direction_of(self, value: int | None) -> str | None:
        """The direction of the **nearest** debit/credit verb pointing at ``value``."""
        if value is None:
            return None
        verbs = [a for a in self.anchors if a.value == value and a.direction != NEUTRAL]
        if not verbs:
            return None
        return min(verbs, key=lambda a: a.gap).direction

    def credit_outside(self, value: int | None, excluded: list[tuple[int, int]]) -> bool:
        """The bank's own wording says money came in: the verb nearest ``value``
        (outside sender text and ``excluded``) is a credit verb within reach."""
        verbs = [
            item
            for item in self.anchors
            if item.value == value and not item.label and not _inside(item.start, excluded)
        ]
        if not verbs:
            return False
        nearest = min(verbs, key=lambda item: item.gap)
        return nearest.direction == CREDIT and nearest.gap <= CREDIT_REACH


def _nearest(
    figures: list[MoneyFigure], start: int, end: int, reach: int
) -> tuple[MoneyFigure, int] | None:
    best: tuple[int, int, MoneyFigure] | None = None
    for figure in figures:
        if figure.start >= end:
            gap, side = figure.start - end, 0  # after the word wins a tie
        elif figure.end <= start:
            gap, side = start - figure.end, 1
        else:
            gap, side = 0, 0  # the word sits inside the figure ("Rs.: 75")
        if gap > reach:
            continue
        if best is None or (gap, side) < best[:2]:
            best = (gap, side, figure)
    return (best[2], best[0]) if best else None


# --- Sender-written text, found from the email's own structure ----------------
#
# A bank alert quotes text the payer/payee controls: the card descriptor after
# "at", the payee after "to/by/from (VPA)", a UPI/NEFT/IMPS/NACH narration, a
# remark/info cell, a parenthesised or quoted note. Verbs, labels and balance
# words inside it never anchor or explain a figure — whatever the model chose to
# report as the merchant.
_SPAN_STOP = r"\s+on\s+\d|\s+on\s+[A-Z][a-z]{2}\b|\s*\bref\b|[.;!](?:\s|$)|\n|$"
_SPAN_END = rf"(?={_SPAN_STOP})"
_PAYEE_SPAN_RE = re.compile(rf"\b(?:to|by|from)\s+VPA\s+.{{1,160}}?{_SPAN_END}", re.IGNORECASE)
_CUE_SPAN_RE = re.compile(
    rf"\b(?:at|to|by|from)\s+.{{1,120}}?(?={_SPAN_STOP}|\s*\bavl\b)", re.IGNORECASE
)
_NARRATION_SPAN_RE = re.compile(
    rf"\b(?:UPI|NEFT|IMPS|RTGS|NACH|ACH)(?:-(?:DR|CR))?[/\-].{{0,160}}?{_SPAN_END}",
    re.IGNORECASE,
)
_REMARK_SPAN_RE = re.compile(
    r"\b(?:remarks?|narration|info|description|desc|particulars|note|message)\s*[:\-]"
    rf".{{0,120}}?(?={_SPAN_STOP})",
    re.IGNORECASE,
)
_QUOTED_SPAN_RE = re.compile(r"\([^()\n]{0,80}\)|\"[^\"\n]{0,80}\"")


def sender_spans(text: str) -> list[tuple[int, int]]:
    """Where sender-written text sits in a (normalised) body, as ``(start, end)``."""
    spans: list[tuple[int, int]] = []
    for pattern in (
        _PAYEE_SPAN_RE,
        _CUE_SPAN_RE,
        _NARRATION_SPAN_RE,
        _REMARK_SPAN_RE,
        _QUOTED_SPAN_RE,
    ):
        for match in pattern.finditer(text):
            # The cue word itself ("at", "to VPA") is the bank's; what follows is not.
            cue = re.match(r"\S+\s+(?:VPA\s+)?", match.group(0), re.IGNORECASE)
            skip = cue.end() if cue and pattern in (_PAYEE_SPAN_RE, _CUE_SPAN_RE) else 0
            spans.append((match.start() + skip, match.end()))
    return spans


def _inside(position: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= position < end for start, end in spans)


def anchor(body: str) -> Anchoring:
    """Anchor each verb, amount label and balance word to its nearest rupee figure.

    Words inside sender-written text (``sender_spans``) are skipped: they can
    neither point at an amount nor explain a figure away.
    """
    text = normalize_text(body)
    spans = sender_spans(text)
    # A zero figure ("Total amount due is now Rs.0.00") can never be the amount.
    rupees = [f for f in money_figures(text) if not f.foreign and f.value > 0]
    result = Anchoring(figures={figure.value for figure in rupees}, spans=spans)
    for pattern, direction in _VERBS:
        for match in pattern.finditer(text):
            if _inside(match.start(), spans):
                continue
            found = _nearest(rupees, match.start(), match.end(), _ANCHOR_REACH)
            if found is not None:
                figure, gap = found
                result.anchors.append(
                    Anchor(figure.value, direction, match.start(), match.end(), gap)
                )
    for pattern in _LABELS:
        for match in pattern.finditer(text):
            if _inside(match.start(), spans):
                continue
            after = [figure for figure in rupees if figure.start >= match.start()]
            found = _nearest(after, match.start(), match.end(), 12)
            if found is not None:
                figure, gap = found
                result.anchors.append(
                    Anchor(figure.value, NEUTRAL, match.start(), match.end(), gap, label=True)
                )
    for match in _BALANCE_RE.finditer(text):
        if _inside(match.start(), spans):
            continue
        # "Avl Bal Rs X": a balance word points forward; only when nothing follows
        # within reach does a figure right before it count ("X is your balance").
        after = [figure for figure in rupees if figure.start >= match.end()]
        found = _nearest(after, match.start(), match.end(), 40) or _nearest(
            rupees, match.start(), match.end(), 15
        )
        if found is not None:
            result.balance.add(found[0].value)
    return result
