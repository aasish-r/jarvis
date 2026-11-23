"""Statement password recipes: token vocabulary, builder and matcher (#543).

A **recipe** is an ordered list of **tokens** (``NAME4_UPPER``, ``DDMM``, ...). Each
token is built from one private fact (or, for the card's last 4 and the loan account
number, from the *context* read out of the mail or the PDF). Joined, the tokens are
the password. This module is the vocabulary and the maths: it turns a recipe plus
facts into a password (:func:`build`), describes a recipe in plain English
(:func:`label`), and works backwards from a typed password to a recipe
(:func:`match_password`).

:data:`SEED` re-expresses every pattern of ``statement_patterns`` (cards, CAS,
lenders, fallback) as a recipe with the same id and order, so ids already remembered
on accounts keep working.

Pure: no I/O, no logging. Hard rule: no fact value, derived or typed password is ever
logged, returned in an exception message or sent anywhere. Every object that holds
one hides it from ``repr``/``str``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import product

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
MOBILE_RE = re.compile(r"^[6-9][0-9]{9}$")  # an Indian mobile, without +91
_MASKED_RE = re.compile(r"^[Xx*•]{2,}")

MAX_TOKENS = 3  # the longest recipe match_password will learn by search
_SCOPED_FIELDS = frozenset({"card_last4", "customer_id", "statement_password"})
_MAX_VALUES = 8  # card last-4s tried per token: bounds the search

# The private fields a token may need, and the scope each is stored under.
FIELDS = (
    "first_name",
    "last_name",
    "date_of_birth",
    "pan",
    "mobile",
    "card_last4",  # scope: card account id
    "customer_id",  # scope: institution name
    "statement_password",  # scope: account id, or cas:depository / cas:rta
)


class Facts(dict[str, object]):
    """``field -> value``; ``card_last4`` may be a tuple of values.

    Values are ``str`` (``date_of_birth`` is a :class:`datetime.date`). ``repr`` and
    ``str`` hide everything, so facts can never reach a log by accident.
    """

    def __repr__(self) -> str:
        return "Facts(<hidden>)"

    __str__ = __repr__


@dataclass(frozen=True)
class Context:
    """What the mail or PDF itself says. ``repr`` hides it."""

    card_last4: str | None = None
    loan_account: str | None = None  # as the report names it; masked is fine

    def __repr__(self) -> str:
        return "Context(<hidden>)"

    __str__ = __repr__


@dataclass(frozen=True)
class Recipe:
    id: str
    tokens: tuple[str, ...]


@dataclass(frozen=True)
class Missing:
    """``build`` could not finish. ``fields`` are the private facts that are absent.

    ``fields`` is empty when what is absent is context (no card last 4 or loan
    account number in the mail/PDF) or when the facts are too short to build from.
    """

    fields: tuple[str, ...]


@dataclass(frozen=True)
class Learned:
    """A recipe of up to :data:`MAX_TOKENS` tokens that rebuilds the password exactly."""

    recipe: Recipe


@dataclass(frozen=True)
class NearMiss:
    """A tried recipe matches the password's shape but one field's part differs.

    ``corrected_value`` is the new fact value (a ``date`` for ``date_of_birth``).
    It is private: it is left out of ``repr``.
    """

    recipe: Recipe
    field: str
    corrected_value: object = field(repr=False)


# --- Rendering -------------------------------------------------------------------


@dataclass(frozen=True)
class _Account:
    full: str | None
    digits: str


def _account(value: str | None) -> _Account | None:
    """The loan account as the patterns use it (``None`` when it has no digits).

    Spaces, dashes and slashes drop. A masked number keeps only its trailing digits;
    the full-number token needs the real thing.
    """
    raw = re.sub(r"[\s\-/]", "", value or "")
    if not raw:
        return None
    masked = bool(_MASKED_RE.match(raw))
    visible = _MASKED_RE.sub("", raw)
    trailing = re.search(r"[0-9]+$", visible)
    digits = trailing.group(0) if trailing else ""
    if not digits:
        return None
    full = None if masked or not re.fullmatch(r"[A-Za-z0-9]+", visible) else visible.upper()
    return _Account(full=full, digits=digits)


def _letters(value: object) -> str:
    return re.sub(r"[^A-Za-z]", "", value if isinstance(value, str) else "")


def _str(facts: Mapping[str, object], name: str) -> str | None:
    value = facts.get(name)
    return value.strip() if isinstance(value, str) and value.strip() else None


def _dob(facts: Mapping[str, object]) -> date | None:
    value = facts.get("date_of_birth")
    return value if isinstance(value, date) else None


def _card_values(facts: Mapping[str, object], context: Context) -> list[str]:
    if context.card_last4 and re.fullmatch(r"[0-9]{4}", context.card_last4):
        return [context.card_last4]
    raw = facts.get("card_last4")
    values = [raw] if isinstance(raw, str) else list(raw) if isinstance(raw, tuple) else []
    return [v for v in values if isinstance(v, str) and re.fullmatch(r"[0-9]{4}", v)][:_MAX_VALUES]


def _name_letters(facts: Mapping[str, object], count: int) -> tuple[str | None, tuple[str, ...]]:
    """First ``count`` letters of the first name, topped up by the last name."""
    first = _letters(facts.get("first_name"))
    if len(first) >= count:
        return first[:count], ()
    last = _letters(facts.get("last_name"))
    both = first + last
    if len(both) >= count:
        return both[:count], ()
    if not first:
        return None, ("first_name",)
    return None, (() if last else ("last_name",))


Renderer = Callable[[Mapping[str, object], Context], tuple[list[str], tuple[str, ...]]]
# A renderer returns (candidate strings, missing private fields). No strings and no
# missing fields means "cannot build from what is known".


def _simple(fields: tuple[str, ...], fn: Callable[[Mapping[str, object]], str | None]) -> Renderer:
    def render(facts: Mapping[str, object], _ctx: Context) -> tuple[list[str], tuple[str, ...]]:
        absent = tuple(name for name in fields if not _present(facts, name))
        if absent:
            return [], absent
        value = fn(facts)
        return ([value] if value else []), ()

    return render


def _present(facts: Mapping[str, object], name: str) -> bool:
    if name == "date_of_birth":
        return _dob(facts) is not None
    if name == "card_last4":
        raw = facts.get("card_last4")
        return bool(raw) and (isinstance(raw, str | tuple))
    return _str(facts, name) is not None


def _name(count: int, case: Callable[[str], str]) -> Renderer:
    def render(facts: Mapping[str, object], _ctx: Context) -> tuple[list[str], tuple[str, ...]]:
        value, absent = _name_letters(facts, count)
        return ([case(value)] if value else []), absent

    return render


def _dob_fmt(fmt: Callable[[date], str]) -> Renderer:
    return _simple(("date_of_birth",), lambda facts: fmt(_dob(facts)))  # type: ignore[arg-type]


def _pan(case: Callable[[str], str]) -> Renderer:
    return _simple(("pan",), lambda facts: case(_str(facts, "pan") or ""))


def _mobile(facts: Mapping[str, object]) -> str | None:
    value = _str(facts, "mobile")
    return value if value and MOBILE_RE.match(value) else None


def _card(facts: Mapping[str, object], ctx: Context) -> tuple[list[str], tuple[str, ...]]:
    values = _card_values(facts, ctx)
    if values:
        return values, ()
    return [], (() if _present(facts, "card_last4") else ("card_last4",))


def _from_account(pick: Callable[[_Account], str | None]) -> Renderer:
    def render(_facts: Mapping[str, object], ctx: Context) -> tuple[list[str], tuple[str, ...]]:
        account = _account(ctx.loan_account)
        value = pick(account) if account else None
        return ([value] if value else []), ()

    return render


def _last(count: int) -> Callable[[_Account], str | None]:
    return lambda a: a.digits[-count:] if len(a.digits) >= count else None


@dataclass(frozen=True)
class Token:
    name: str
    field: str | None  # the private field it needs; None when read from the context
    scope: str | None  # what the field is stored against
    label: str  # plain English
    render: Renderer = field(repr=False)
    recoverable: bool = False  # a differing part can be turned back into the field

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "_", self.name.lower()).strip("_")


def _tok(
    name: str,
    fld: str | None,
    scope: str | None,
    label: str,
    render: Renderer,
    recoverable: bool = False,
) -> tuple[str, Token]:
    return name, Token(name, fld, scope, label, render, recoverable)


TOKENS: dict[str, Token] = dict(
    [
        _tok(
            "NAME4_UPPER",
            "first_name",
            None,
            "first 4 letters of your first name in capitals",
            _name(4, str.upper),
        ),
        _tok(
            "NAME4_LOWER",
            "first_name",
            None,
            "first 4 letters of your first name in small letters",
            _name(4, str.lower),
        ),
        _tok(
            "NAME5_UPPER",
            "first_name",
            None,
            "first 5 letters of your first name in capitals",
            _name(5, str.upper),
        ),
        _tok(
            "NAME5_LOWER",
            "first_name",
            None,
            "first 5 letters of your first name in small letters",
            _name(5, str.lower),
        ),
        _tok(
            "DDMM",
            "date_of_birth",
            None,
            "day and month of birth",
            _dob_fmt(lambda d: f"{d.day:02d}{d.month:02d}"),
            True,
        ),
        _tok(
            "DDMMYYYY",
            "date_of_birth",
            None,
            "date of birth as DDMMYYYY",
            _dob_fmt(lambda d: f"{d.day:02d}{d.month:02d}{d.year:04d}"),
            True,
        ),
        _tok(
            "DD/MM/YYYY",
            "date_of_birth",
            None,
            "date of birth as DD/MM/YYYY",
            _dob_fmt(lambda d: f"{d.day:02d}/{d.month:02d}/{d.year:04d}"),
            True,
        ),
        _tok(
            "YYYY",
            "date_of_birth",
            None,
            "year of birth",
            _dob_fmt(lambda d: f"{d.year:04d}"),
            True,
        ),
        _tok("PAN_UPPER", "pan", None, "PAN in capitals", _pan(str.upper), True),
        _tok("PAN_LOWER", "pan", None, "PAN in small letters", _pan(str.lower), True),
        _tok(
            "CARD_LAST4", "card_last4", "card account id", "last 4 digits of the card", _card, True
        ),
        _tok(
            "MOBILE",
            "mobile",
            None,
            "mobile number",
            _simple(("mobile",), _mobile),
            True,
        ),
        _tok(
            "MOBILE_LAST4",
            "mobile",
            None,
            "last 4 digits of your mobile number",
            _simple(("mobile",), lambda f: (_mobile(f) or "")[-4:] or None),
        ),
        _tok(
            "CUSTOMER_ID",
            "customer_id",
            "institution name",
            "customer ID",
            _simple(("customer_id",), lambda f: _str(f, "customer_id")),
            True,
        ),
        _tok(
            "ACCOUNT_FULL",
            None,
            None,
            "full loan account number",
            _from_account(lambda a: a.full),
        ),
        _tok(
            "ACCOUNT_LAST4",
            None,
            None,
            "last 4 digits of the loan account number",
            _from_account(_last(4)),
        ),
        _tok(
            "ACCOUNT_LAST5",
            None,
            None,
            "last 5 digits of the loan account number",
            _from_account(_last(5)),
        ),
        _tok(
            "ACCOUNT_LAST6",
            None,
            None,
            "last 6 digits of the loan account number",
            _from_account(_last(6)),
        ),
        _tok(
            "STATEMENT_PASSWORD",
            "statement_password",
            "account id, or cas:depository / cas:rta",
            "the statement password you set",
            _simple(("statement_password",), lambda f: _str(f, "statement_password")),
        ),
    ]
)

# Tokens match_password may combine. The typed password itself is not one: it would
# match everything and teach nothing.
_SEARCHABLE = tuple(name for name in TOKENS if name != "STATEMENT_PASSWORD")


def _token(name: str) -> Token:
    try:
        return TOKENS[name]
    except KeyError:
        raise ValueError(f"unknown recipe token: {name!r}") from None


# --- Public API ------------------------------------------------------------------


def build_all(recipe: Recipe, facts: Mapping[str, object], context: Context) -> list[str] | Missing:
    """Every password the recipe can build (several when a card has several last 4s)."""
    parts: list[list[str]] = []
    missing: list[str] = []
    unbuildable = False
    for name in recipe.tokens:
        values, absent = _token(name).render(facts, context)
        missing.extend(f for f in absent if f not in missing)
        if not values:
            unbuildable = True
        parts.append(values)
    if missing or unbuildable:
        return Missing(tuple(missing))
    out: list[str] = []
    for combo in product(*parts):
        password = "".join(combo)
        if password not in out:
            out.append(password)
    return out


def build(recipe: Recipe, facts: Mapping[str, object], context: Context) -> str | Missing:
    """The password, or :class:`Missing` naming exactly the absent private fields."""
    result = build_all(recipe, facts, context)
    return result if isinstance(result, Missing) else result[0]


def label(recipe: Recipe) -> str:
    """Plain English: "first 4 letters of your first name in capitals + day and month of birth"."""
    return " + ".join(_token(name).label for name in recipe.tokens)


# --- Seed tables -----------------------------------------------------------------


def _r(recipe_id: str, *tokens: str) -> Recipe:
    return Recipe(recipe_id, tokens)


# Same ids and order as statement_patterns.PATTERNS (card issuers and CAS).
CARD_SEED: dict[str, tuple[Recipe, ...]] = {
    "hdfc": (
        _r("hdfc_name4_ddmm_upper", "NAME4_UPPER", "DDMM"),
        _r("hdfc_name4_card4_upper", "NAME4_UPPER", "CARD_LAST4"),
        _r("hdfc_card4_ddmm", "CARD_LAST4", "DDMM"),
        _r("hdfc_dob_ddmmyyyy", "DDMMYYYY"),
        _r("hdfc_pan_upper", "PAN_UPPER"),
    ),
    "icici": (
        _r("icici_name4_ddmm_lower", "NAME4_LOWER", "DDMM"),
        _r("icici_name4_card4_lower", "NAME4_LOWER", "CARD_LAST4"),
        _r("icici_dob_ddmmyyyy", "DDMMYYYY"),
        _r("icici_pan_upper", "PAN_UPPER"),
    ),
    "cas": (
        _r("cas_pan_upper", "PAN_UPPER"),
        _r("cas_pan_lower", "PAN_LOWER"),
    ),
}

# Same ids and order as statement_patterns.LENDER_PATTERNS.
LENDER_SEED: dict[str, tuple[Recipe, ...]] = {
    "bajaj": (
        _r("bajaj_dob_ddmmyyyy", "DDMMYYYY"),
        _r("bajaj_mobile", "MOBILE"),
        _r("bajaj_dob_slashed", "DD/MM/YYYY"),
    ),
    "icici": (
        _r("icici_loan_name4_ddmm_lower", "NAME4_LOWER", "DDMM"),
        _r("icici_loan_account", "ACCOUNT_FULL"),
    ),
    "axis": (_r("axis_loan_name4_ddmm_upper", "NAME4_UPPER", "DDMM"),),
}

# Same ids and order as statement_patterns.FALLBACK_PATTERNS.
FALLBACK_SEED: tuple[Recipe, ...] = (
    _r("loan_dob_ddmmyyyy", "DDMMYYYY"),
    _r("loan_pan_upper", "PAN_UPPER"),
    _r("loan_name4_ddmm_upper", "NAME4_UPPER", "DDMM"),
    _r("loan_name4_ddmm_lower", "NAME4_LOWER", "DDMM"),
    _r("loan_mobile", "MOBILE"),
    _r("loan_account", "ACCOUNT_FULL"),
    _r("loan_account_last4", "ACCOUNT_LAST4"),
    _r("loan_dob_mobile4", "DDMMYYYY", "MOBILE_LAST4"),
    _r("loan_name4_yyyy_upper", "NAME4_UPPER", "YYYY"),
    _r("loan_name5_ddmmyyyy_upper", "NAME5_UPPER", "DDMMYYYY"),
    _r("loan_pan_lower", "PAN_LOWER"),
    _r("loan_account_last5", "ACCOUNT_LAST5"),
    _r("loan_account_last6", "ACCOUNT_LAST6"),
)

SEED: tuple[Recipe, ...] = (
    *(r for table in CARD_SEED.values() for r in table),
    *(r for table in LENDER_SEED.values() for r in table),
    *FALLBACK_SEED,
)


def seed_for_issuer(issuer: str) -> tuple[Recipe, ...]:
    """A card issuer's (or ``cas``) seed recipes, in try order (mirrors ``candidates``)."""
    return CARD_SEED.get(issuer, ())


def seed_for_lender(lender: str | None) -> tuple[Recipe, ...]:
    """The lender's own recipes, then the fallback list (mirrors ``loan_candidates``)."""
    return (*LENDER_SEED.get(lender or "", ()), *FALLBACK_SEED)


def seed_recipe(recipe_id: str) -> Recipe | None:
    return next((r for r in SEED if r.id == recipe_id), None)


# --- Matching --------------------------------------------------------------------


def _renderings(
    facts: Mapping[str, object], context: Context, names: Sequence[str]
) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for name in names:
        values, _ = _token(name).render(facts, context)
        values = [v for v in values if v]
        if values:
            out[name] = values
    return out


def _search(
    password: str, rendered: dict[str, list[str]], size: int, used: tuple[str, ...], acc: str
) -> tuple[str, ...] | None:
    if len(used) == size:
        return used if acc == password else None
    for name, values in rendered.items():
        if name in used:
            continue
        for value in values:
            joined = acc + value
            if password.startswith(joined):
                found = _search(password, rendered, size, (*used, name), joined)
                if found:
                    return found
    return None


def _learned_id(tokens: tuple[str, ...]) -> str:
    return "learned_" + "_".join(_token(name).slug for name in tokens)


def _recover(token: Token, part: str, facts: Mapping[str, object]) -> object | None:
    """The field value a differing ``part`` of ``token`` stands for, or ``None``."""
    if not token.recoverable or token.field is None:
        return None
    saved = _dob(facts)
    try:
        if token.name == "DDMM" and saved and re.fullmatch(r"[0-9]{4}", part):
            return date(saved.year, int(part[2:]), int(part[:2]))
        if token.name == "YYYY" and saved and re.fullmatch(r"[0-9]{4}", part):
            return date(int(part), saved.month, saved.day)
        if token.name == "DDMMYYYY" and re.fullmatch(r"[0-9]{8}", part):
            return date(int(part[4:]), int(part[2:4]), int(part[:2]))
        if token.name == "DD/MM/YYYY" and re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", part):
            return date(int(part[6:]), int(part[3:5]), int(part[:2]))
    except ValueError:
        return None
    if token.name in ("PAN_UPPER", "PAN_LOWER"):
        return part.upper() if PAN_RE.match(part.upper()) else None
    if token.name == "MOBILE":
        return part if MOBILE_RE.match(part) else None
    if token.name == "CARD_LAST4":
        return part if re.fullmatch(r"[0-9]{4}", part) else None
    if token.name == "CUSTOMER_ID":
        return part or None
    return None


def _near_miss(
    password: str, recipe: Recipe, facts: Mapping[str, object], context: Context
) -> NearMiss | None:
    try:
        rendered = [_token(name).render(facts, context)[0] for name in recipe.tokens]
    except ValueError:
        return None
    if not rendered or not all(rendered):
        return None
    for combo in product(*rendered):
        if sum(len(part) for part in combo) != len(password):
            continue
        differing: list[tuple[str, str]] = []
        offset = 0
        for name, part in zip(recipe.tokens, combo, strict=True):
            actual = password[offset : offset + len(part)]
            offset += len(part)
            if actual != part:
                differing.append((name, actual))
        if len(differing) != 1:
            continue
        name, actual = differing[0]
        token = TOKENS[name]
        if token.field in _SCOPED_FIELDS:
            # card_last4 / customer_id are stored per card or institution; the caller
            # cannot tell which saved fact a corrected value would replace.
            return None
        corrected = _recover(token, actual, facts)
        if corrected is not None and token.field is not None:
            return NearMiss(recipe, token.field, corrected)
    return None


def match_password(
    password: str,
    facts: Mapping[str, object],
    context: Context,
    tried: Sequence[Recipe] = (),
) -> Learned | NearMiss | None:
    """Work backwards from a typed password.

    * :class:`Learned`: a recipe of up to 3 tokens rebuilds the password exactly
      (a ``tried`` recipe first, then the shortest, in token order).
    * :class:`NearMiss`: a ``tried`` recipe has the password's shape but exactly one
      field's part differs from the saved fact (a day of birth off by one).
    * ``None`` otherwise.

    Bounded: at most ``len(TOKENS) ** 3`` prefix-pruned steps. Nothing is logged.
    """
    if not password:
        return None
    # Tried recipes may come from web research: one naming a token outside TOKENS is
    # skipped, never an error.
    tried = [r for r in tried if all(name in TOKENS for name in r.tokens)]
    for recipe in tried:
        built = build_all(recipe, facts, context)
        if not isinstance(built, Missing) and password in built:
            return Learned(recipe)
    rendered = _renderings(facts, context, _SEARCHABLE)
    for size in range(1, MAX_TOKENS + 1):
        found = _search(password, rendered, size, (), "")
        if found:
            return Learned(
                next((r for r in tried if r.tokens == found), None)
                or Recipe(_learned_id(found), found)
            )
    for recipe in tried:
        miss = _near_miss(password, recipe, facts, context)
        if miss:
            return miss
    return None


__all__ = [
    "CARD_SEED",
    "FALLBACK_SEED",
    "FIELDS",
    "LENDER_SEED",
    "MAX_TOKENS",
    "SEED",
    "TOKENS",
    "Context",
    "Facts",
    "Learned",
    "Missing",
    "NearMiss",
    "Recipe",
    "Token",
    "build",
    "build_all",
    "label",
    "match_password",
    "seed_for_issuer",
    "seed_for_lender",
    "seed_recipe",
]
