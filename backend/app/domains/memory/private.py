"""Private facts: encrypted details Jarvis uses only in code to open statements (#543).

A private fact is a Memory row with ``category = "private"``: ``private_field`` is
one of :data:`PRIVATE_FIELDS`, ``private_scope`` narrows it (a card account id for
``card_last4``, an institution name for ``customer_id``, an account id or
``cas:depository`` / ``cas:rta`` for ``statement_password``; ``None`` for the
identity fields), ``text`` is a non-secret label and the value lives only in
``value_encrypted`` (the ``app.core.secrets`` seam).

This module is the only reader and writer of the value:

- :func:`set_private` validates and stores one value. Replacing a fact forgets the
  previous row and inserts a new one, so the memory restore path can undo it.
- :func:`forget_private` forgets one.
- :func:`private_state` says which facts are set, with their labels. It never
  decrypts anything, so it is safe for APIs, views and turn contexts.
- :func:`private_values` decrypts every active fact into a :class:`PrivateFacts`
  for in-memory password building only. Its ``repr`` and ``str`` hide everything.
- :func:`reveal_private` decrypts one active fact of its owner, for the owner's
  own tap on Show (#547). No capability or Assistant tool calls it.

Nothing here logs a value, and no exception raised here carries one: a refusal
(:class:`InvalidPrivateFact`) names the field only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.core.secrets import decrypt_secret, encrypt_secret
from app.core.time import today as user_today
from app.domains.memory.models import PRIVATE_FIELDS, Memory

PRIVATE_CATEGORY = "private"
CAS_SCOPES = ("cas:depository", "cas:rta")
# Fields whose scope is required, and the ones that take none.
SCOPED_FIELDS = frozenset({"card_last4", "customer_id", "statement_password"})
UNSCOPED_FIELDS = frozenset(PRIVATE_FIELDS) - SCOPED_FIELDS

NAME_MAX = 60
CUSTOMER_ID_MAX = 40
PASSWORD_MAX = 128
SCOPE_MAX = 80
LABEL_MAX = 120

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
LAST4_RE = re.compile(r"^[0-9]{4}$")
MOBILE_RE = re.compile(r"^[6-9][0-9]{9}$")  # an Indian mobile, without +91
CUSTOMER_ID_RE = re.compile(r"^[A-Za-z0-9-]+$")

FIELD_LABELS = {
    "first_name": "First name",
    "last_name": "Last name",
    "date_of_birth": "Date of birth",
    "pan": "PAN",
    "mobile": "Mobile number",
    "card_last4": "Card's last 4 digits",
    "customer_id": "Customer ID",
    "statement_password": "Statement password",  # pragma: allowlist secret
}
CAS_SCOPE_LABELS = {
    "cas:depository": "CAS password (NSDL / CDSL)",
    "cas:rta": "CAS password (CAMS / KFintech)",
}


class InvalidPrivateFact(ValueError):  # noqa: N818 - a refusal, not a failure
    """A submitted field, scope or value is not valid. Names the field, never the value."""

    def __init__(self, field: str):
        super().__init__(f"{field} is not valid.")
        self.field = field


# --- Values -------------------------------------------------------------------


@dataclass(frozen=True, repr=False)
class PrivateFacts:
    """Every active private fact of one owner, decrypted for in-memory use only.

    ``repr`` and ``str`` hide everything. Never log it, return it, put it in an
    exception or hand it to a prompt: it exists to build statement passwords.
    """

    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: date | None = None
    pan: str | None = None
    mobile: str | None = None  # ten digits, no country code
    # card account id -> that card's last 4
    card_last4: dict[str, str] = field(default_factory=dict)
    # institution name -> customer id
    customer_id: dict[str, str] = field(default_factory=dict)
    # account id or CAS scope -> password exactly as typed
    statement_password: dict[str, str] = field(default_factory=dict)

    def __repr__(self) -> str:
        return "PrivateFacts(<hidden>)"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    @property
    def card_last4s(self) -> tuple[str, ...]:
        """Every card's last 4, deduplicated, in a stable order."""
        seen: list[str] = []
        for value in self.card_last4.values():
            if value not in seen:
                seen.append(value)
        return tuple(seen)

    def get(self, field_name: str, scope: str | None = None) -> str | date | None:
        """One value by ``(field, scope)``, or ``None`` when it is not set."""
        if field_name in UNSCOPED_FIELDS:
            return getattr(self, field_name)
        if field_name not in SCOPED_FIELDS:
            return None
        values: dict = getattr(self, field_name)
        return values.get(scope)

    def has(self, field_name: str, scope: str | None = None) -> bool:
        return self.get(field_name, scope) is not None


@dataclass(frozen=True)
class PrivateFactState:
    """What a read may say about one fact: which it is, its label, that it is set."""

    memory_id: str
    field: str
    scope: str | None
    label: str
    set: bool = True


@dataclass(frozen=True)
class PrivateWrite:
    """The outcome of :func:`set_private`: the new row and the row it replaced.

    ``replaced_id`` is the forgotten previous row (``None`` when the fact is new);
    restoring it through the memory restore path is the Undo of a replacement.
    """

    memory_id: str
    replaced_id: str | None
    label: str


# --- Validation ---------------------------------------------------------------


def _clean_name(field_name: str, value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned or len(cleaned) > NAME_MAX or not any(c.isalpha() for c in cleaned):
        raise InvalidPrivateFact(field_name)
    return cleaned


_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for name in names
}
_ISO_DOB_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_NUMERIC_DOB_RE = re.compile(r"^(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{4})$")
_COMPACT_DOB_RE = re.compile(r"^(\d{2})(\d{2})(\d{4})$")
_DAY_MONTH_DOB_RE = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?[ \-/.]+([a-z]+)\.?,?[ \-/.]+(\d{4})$")
_MONTH_DAY_DOB_RE = re.compile(r"^([a-z]+)\.?[ \-/.]+(\d{1,2})(?:st|nd|rd|th)?,?[ \-/.]+(\d{4})$")


def _parse_dob(value: str) -> date:
    """A date of birth as people type it in India: day first.

    ``1990-04-07``, ``07/04/1990`` (also ``-``, ``.`` or a space), ``07041990``,
    ``7 Apr 1990``, ``7th April, 1990``, ``April 7, 1990``. A two-digit year is
    refused: ``07/04/90`` could be 1990 or 2090 only by guessing.
    """
    text = " ".join(value.strip().lower().split())
    if match := _ISO_DOB_RE.match(text):
        year, month, day = match.groups()
    elif match := _NUMERIC_DOB_RE.match(text) or _COMPACT_DOB_RE.match(text):
        day, month, year = match.groups()
    elif match := _DAY_MONTH_DOB_RE.match(text):
        day, name, year = match.groups()
        month = _MONTHS.get(name)
    elif match := _MONTH_DAY_DOB_RE.match(text):
        name, day, year = match.groups()
        month = _MONTHS.get(name)
    else:
        raise ValueError("not a date")
    if month is None:
        raise ValueError("not a month")
    return date(int(year), int(month), int(day))


def _clean_dob(value: str, today: date | None = None) -> str:
    """Canonical ISO date of birth. ``today`` is the owner's local date; without one
    (masking only needs the shape) the not-in-the-future check is skipped."""
    try:
        dob = _parse_dob(value)
    except ValueError:
        raise InvalidPrivateFact("date_of_birth") from None
    if (today is not None and dob >= today) or dob.year < 1900:
        raise InvalidPrivateFact("date_of_birth")
    return dob.isoformat()


def _clean_pan(value: str) -> str:
    pan = "".join(value.split()).upper()
    if not PAN_RE.match(pan):
        raise InvalidPrivateFact("pan")
    return pan


def _clean_mobile(value: str) -> str:
    """Ten digits; a ``+91``/``91``/``0`` prefix, spaces and dashes are dropped."""
    digits = "".join(char for char in value if char not in " -()")
    if digits.startswith("+91"):
        digits = digits[3:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not MOBILE_RE.match(digits):
        raise InvalidPrivateFact("mobile")
    return digits


def _clean_last4(value: str) -> str:
    digits = value.strip()
    if not LAST4_RE.match(digits):
        raise InvalidPrivateFact("card_last4")
    return digits


def _clean_customer_id(value: str) -> str:
    cleaned = "".join(value.split())
    if not cleaned or len(cleaned) > CUSTOMER_ID_MAX or not CUSTOMER_ID_RE.match(cleaned):
        raise InvalidPrivateFact("customer_id")
    return cleaned


def _clean_password(value: str) -> str:
    # Kept exactly as typed: a password's spaces and case are part of it.
    if not value.strip() or len(value) > PASSWORD_MAX:
        raise InvalidPrivateFact("statement_password")
    return value


_CLEANERS = {
    "first_name": lambda value: _clean_name("first_name", value),
    "last_name": lambda value: _clean_name("last_name", value),
    "date_of_birth": _clean_dob,  # takes ``today`` too; see clean_value
    "pan": _clean_pan,
    "mobile": _clean_mobile,
    "card_last4": _clean_last4,
    "customer_id": _clean_customer_id,
    "statement_password": _clean_password,
}


def clean_value(field_name: str, value: Any, *, today: date | None = None) -> str:
    """The canonical stored form of ``value`` for ``field_name``; refuses naming the field.

    ``today`` is the owner's local date (``app.core.time.today``); a date of birth is
    refused when it is not before it."""
    if field_name not in _CLEANERS:
        raise InvalidPrivateFact("field")
    if not isinstance(value, str):
        raise InvalidPrivateFact(field_name)
    if field_name == "date_of_birth":
        return _clean_dob(value, today)
    return _CLEANERS[field_name](value)


def clean_scope(field_name: str, scope: Any) -> str | None:
    """Validate the scope a field takes: the identity fields take none; ``card_last4``,
    ``customer_id`` and ``statement_password`` need one."""
    if field_name not in _CLEANERS:
        raise InvalidPrivateFact("field")
    if scope is not None and not isinstance(scope, str):
        raise InvalidPrivateFact("scope")
    scope = (scope.strip() or None) if scope else None
    if field_name in UNSCOPED_FIELDS:
        if scope:
            raise InvalidPrivateFact("scope")
        return None
    if scope is None:
        raise InvalidPrivateFact("scope")
    if len(scope) > SCOPE_MAX:
        raise InvalidPrivateFact("scope")
    if scope.startswith("cas:") and (field_name != "statement_password" or scope not in CAS_SCOPES):
        raise InvalidPrivateFact("scope")
    return scope


def default_label(field_name: str, scope: str | None) -> str:
    """A non-secret label for a fact when the caller gives none."""
    if field_name == "statement_password" and scope in CAS_SCOPE_LABELS:
        return CAS_SCOPE_LABELS[scope]
    if field_name == "customer_id" and scope:
        return f"{scope} customer ID"
    return FIELD_LABELS[field_name]


# --- Reads and writes ---------------------------------------------------------


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def _active_row(
    db: AsyncSession, user_id: str, field_name: str, scope: str | None
) -> Memory | None:
    statement = select(Memory).where(
        Memory.user_id == user_id,
        Memory.category == PRIVATE_CATEGORY,
        Memory.status == "active",
        Memory.private_field == field_name,
    )
    statement = statement.where(
        Memory.private_scope.is_(None) if scope is None else Memory.private_scope == scope
    )
    return (await db.execute(statement)).scalars().first()


async def set_private(
    db: AsyncSession,
    user_id: str,
    field: str,
    scope: str | None,
    value: Any,
    *,
    label: str | None = None,
    source_message_id: str | None = None,
) -> PrivateWrite:
    """Store one private fact, replacing the active one for ``(field, scope)``.

    The value is validated and normalized (:func:`clean_value`) before anything is
    written; a refusal names the field only. ``label`` is the non-secret display text
    (an account-scoped caller passes the account's name, e.g. "HDFC Regalia card");
    without one a default label is used. A replacement keeps the previous label
    unless a new one is given. Flushes; the caller commits.
    """
    scope = clean_scope(field, scope)
    stored = clean_value(field, value, today=await user_today(db, user_id))
    if label is not None:
        label = " ".join(label.split())[:LABEL_MAX] or None
    previous = await _active_row(db, user_id, field, scope)
    replaced_id: str | None = None
    if previous is not None:
        replaced_id = previous.id
        label = label or previous.text
        previous.status = "forgotten"
        previous.forgotten_at = _utcnow()
        # The partial unique index admits one active row: retire the old one first.
        await db.flush()
    row = Memory(
        user_id=user_id,
        text=label or default_label(field, scope),
        category=PRIVATE_CATEGORY,
        source="user_stated",
        source_message_id=source_message_id,
        status="active",
        private_field=field,
        private_scope=scope,
        value_encrypted=encrypt_secret(stored),
    )
    db.add(row)
    await db.flush()
    write_effect(EffectResource.memory)
    return PrivateWrite(memory_id=row.id, replaced_id=replaced_id, label=row.text)


async def forget_private(db: AsyncSession, user_id: str, field: str, scope: str | None) -> bool:
    """Forget the active fact for ``(field, scope)``; ``True`` when one was forgotten."""
    scope = clean_scope(field, scope)
    row = await _active_row(db, user_id, field, scope)
    if row is None:
        return False
    row.status = "forgotten"
    row.forgotten_at = _utcnow()
    await db.flush()
    write_effect(EffectResource.memory)
    return True


async def _active_rows(db: AsyncSession, user_id: str) -> list[Memory]:
    result = await db.execute(
        select(Memory)
        .where(
            Memory.user_id == user_id,
            Memory.category == PRIVATE_CATEGORY,
            Memory.status == "active",
        )
        .order_by(Memory.created_at, Memory.id)
    )
    return list(result.scalars().all())


async def private_state(db: AsyncSession, user_id: str) -> list[PrivateFactState]:
    """Every active private fact by label, set-flag only, in vocabulary order. Decrypts nothing."""
    order = {name: index for index, name in enumerate(PRIVATE_FIELDS)}
    rows = sorted(
        await _active_rows(db, user_id),
        key=lambda row: (order.get(row.private_field or "", len(order)), row.text, row.id),
    )
    return [
        PrivateFactState(
            memory_id=row.id,
            field=row.private_field or "",
            scope=row.private_scope,
            label=row.text,
        )
        for row in rows
    ]


def _decrypted(row: Memory) -> str | None:
    """One row's stored value, or ``None`` when it no longer decrypts or validates.

    A rotated key or a stored date that is no longer ISO reads as "not set"; nothing
    about it is logged.
    """
    if not row.value_encrypted or row.private_field not in _CLEANERS:
        return None
    try:
        value = decrypt_secret(row.value_encrypted)
    except Exception:  # noqa: BLE001 - a rotated secret reads as "not set"
        return None
    if row.private_field == "date_of_birth":
        try:
            date.fromisoformat(value)
        except ValueError:
            return None
    return value


async def private_values(db: AsyncSession, user_id: str) -> PrivateFacts:
    """Decrypt every active private fact for in-memory password building (code only).

    A value that no longer decrypts (a rotated key) or no longer validates reads as
    not set; nothing about it is logged.
    """
    unscoped: dict[str, Any] = {}
    card_last4: dict[str, str] = {}
    customer_id: dict[str, str] = {}
    statement_password: dict[str, str] = {}
    for row in await _active_rows(db, user_id):
        value = _decrypted(row)
        if value is None:
            continue
        field_name = row.private_field
        if field_name == "date_of_birth":
            unscoped[field_name] = date.fromisoformat(value)
        elif field_name in UNSCOPED_FIELDS:
            unscoped[field_name] = value
        elif field_name == "card_last4" and row.private_scope:
            card_last4[row.private_scope] = value
        elif field_name == "customer_id" and row.private_scope:
            customer_id[row.private_scope] = value
        elif field_name == "statement_password" and row.private_scope:
            statement_password[row.private_scope] = value
    return PrivateFacts(
        **unscoped,
        card_last4=card_last4,
        customer_id=customer_id,
        statement_password=statement_password,
    )


async def reveal_private(db: AsyncSession, user_id: str, memory_id: str) -> tuple[str, str] | None:
    """``(field, value)`` of one owner's active private fact, for their tap on Show (#547).

    ``None`` for anything else alike: an unknown id, another owner's row, a forgotten
    row, a non-private row, or a value that no longer decrypts. The value is returned
    as stored (normalized on write) and never logged.
    """
    row = (
        await db.execute(
            select(Memory).where(
                Memory.id == memory_id,
                Memory.user_id == user_id,
                Memory.category == PRIVATE_CATEGORY,
                Memory.status == "active",
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    value = _decrypted(row)
    if value is None:
        return None
    return row.private_field or "", value
