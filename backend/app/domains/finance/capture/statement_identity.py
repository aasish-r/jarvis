"""The Statement identity and per-card statement passwords: write-only secrets (#528).

The owner types these into Money settings, nowhere else. One Fernet-encrypted JSON
blob on ``finance_settings`` holds first name, last name, date of birth, PAN and
optionally each card's last four digits and the mobile number (for lenders whose
loan reports open with it, #541); the capture crypto seam encrypts it
exactly as the CAS passwords. Nothing here is ever returned by an API (a read says
only which fields are set), written to memory, a prompt, a view, a turn context or a
log, and no error raised from here carries a submitted value.

A card's or loan's own password (the fallback when no pattern opens its statement
or report) is stored encrypted on that account the same way:
:func:`set_statement_password` / :func:`statement_password`, with the card-only
names :func:`set_card_password` / :func:`card_password` kept for card callers.

Since #543 capture reads only private facts (``memory.private.private_values``), so
both writers also store what they save there through ``memory.private.set_private``
(mapped as the ``2026_11_23_private_facts_and_statement_formats`` data step maps
them) and :func:`identity_state` reads the private facts. The legacy columns are still
written so a rollback reads current values; these routes go in a later #543 wave.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance.capture.crypto import decrypt_secret, encrypt_secret
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceCasStatement,
    FinanceLoanReport,
)
from app.domains.finance.capture.statement_patterns import LAST4_RE, MOBILE_RE, PAN_RE, Identity
from app.domains.finance.models import (
    DEFAULT_BUFFER_MINOR,
    DEFAULT_CURRENCY,
    DEFAULT_PAYDAY_DAY,
    FinanceAccount,
    FinanceSettings,
)
from app.domains.memory import private as private_facts

logger = logging.getLogger(__name__)

NAME_MAX = 60
PASSWORD_MAX = 128
MAX_CARDS = 12
_RETRY_ON_SECRET = ("needs_password", "wrong_password", "unreadable")
FIELDS = ("first_name", "last_name", "date_of_birth", "pan", "card_last4s", "mobile")
# Accounts that can hold their own statement password: a card's statement, a loan's report.
PASSWORD_KINDS = ("credit_card", "loan")


class InvalidIdentity(ValueError):  # noqa: N818 - a refusal, not a failure
    """A submitted field is malformed. Names the field, never its value."""

    def __init__(self, field: str):
        super().__init__(f"{field} is not valid.")
        self.field = field


@dataclass(frozen=True)
class IdentityState:
    """All a read ever says: which parts are set."""

    first_name_set: bool = False
    last_name_set: bool = False
    date_of_birth_set: bool = False
    pan_set: bool = False
    card_last4s_set: bool = False
    mobile_set: bool = False


async def _settings_row(db: AsyncSession, user_id: str) -> FinanceSettings | None:
    result = await db.execute(select(FinanceSettings).where(FinanceSettings.user_id == user_id))
    return result.scalar_one_or_none()


def _decode(ciphertext: bytes | None, user_id: str) -> dict[str, Any]:
    if not ciphertext:
        return {}
    try:
        data = json.loads(decrypt_secret(ciphertext))
    except Exception:  # noqa: BLE001 - a rotated secret reads as "not set"
        logger.warning("finance statement identity cannot be decrypted user=%s", user_id)
        return {}
    return data if isinstance(data, dict) else {}


def _clean_text(field: str, value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidIdentity(field)
    cleaned = " ".join(value.split())
    if not cleaned:
        return None
    if len(cleaned) > NAME_MAX or not any(char.isalpha() for char in cleaned):
        raise InvalidIdentity(field)
    return cleaned


def _clean_pan(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidIdentity("pan")
    pan = "".join(value.split()).upper()
    if not pan:
        return None
    if not PAN_RE.match(pan):
        raise InvalidIdentity("pan")
    return pan


def _clean_dob(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidIdentity("date_of_birth")
    if not value.strip():
        return None
    try:
        dob = date.fromisoformat(value.strip())
    except ValueError:
        raise InvalidIdentity("date_of_birth") from None
    if dob >= date.today() or dob.year < 1900:
        raise InvalidIdentity("date_of_birth")
    return dob.isoformat()


def _clean_last4s(value: Any) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > MAX_CARDS:
        raise InvalidIdentity("card_last4s")
    digits: list[str] = []
    for item in value:
        item = item.strip() if isinstance(item, str) else item
        if not isinstance(item, str) or not LAST4_RE.match(item):
            raise InvalidIdentity("card_last4s")
        if item not in digits:
            digits.append(item)
    return digits or None


def _clean_mobile(value: Any) -> str | None:
    """Ten digits; a ``+91``/``91``/``0`` prefix, spaces and dashes are dropped."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidIdentity("mobile")
    digits = "".join(char for char in value if char not in " -()")
    if not digits:
        return None
    if digits.startswith("+91"):
        digits = digits[3:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not MOBILE_RE.match(digits):
        raise InvalidIdentity("mobile")
    return digits


_CLEANERS = {
    "first_name": lambda value: _clean_text("first_name", value),
    "last_name": lambda value: _clean_text("last_name", value),
    "date_of_birth": _clean_dob,
    "pan": _clean_pan,
    "card_last4s": _clean_last4s,
    "mobile": _clean_mobile,
}


async def identity_state(db: AsyncSession, user_id: str) -> IdentityState:
    """Which identity facts capture can use: read from the private facts, decrypting nothing."""
    fields = {fact.field for fact in await private_facts.private_state(db, user_id)}
    return IdentityState(
        first_name_set="first_name" in fields,
        last_name_set="last_name" in fields,
        date_of_birth_set="date_of_birth" in fields,
        pan_set="pan" in fields,
        card_last4s_set="card_last4" in fields,
        mobile_set="mobile" in fields,
    )


_IDENTITY_FACTS = ("first_name", "last_name", "date_of_birth", "pan", "mobile")


def _card_label(name: str) -> str:
    return name if "card" in name.lower() else f"{name} card"


async def _put_fact(
    db: AsyncSession,
    user_id: str,
    current: private_facts.PrivateFacts,
    field: str,
    scope: str | None,
    value: str,
    label: str | None = None,
) -> None:
    """Store one private fact unless the same value is already stored (no churn)."""
    known = current.get(field, scope)
    if isinstance(known, date):
        known = known.isoformat()
    if known == value:
        return
    await private_facts.set_private(db, user_id, field, scope, value, label=label)


async def _cards(db: AsyncSession, user_id: str) -> list[FinanceAccount]:
    result = await db.execute(
        select(FinanceAccount)
        .where(FinanceAccount.user_id == user_id, FinanceAccount.kind == "credit_card")
        .order_by(FinanceAccount.created_at, FinanceAccount.id)
    )
    return list(result.scalars().all())


async def _sync_private_identity(db: AsyncSession, user_id: str, cleaned: dict[str, Any]) -> None:
    """Write the submitted identity into private facts, as the #543 migration maps it.

    An identity field is an unscoped fact. Each card's last four goes on the card
    account with those digits, or on the one card with no digits when exactly one
    number is left; a number that fits no card is not stored. A cleared field forgets
    its fact (all ``card_last4`` facts for a cleared list).
    """
    current = await private_facts.private_values(db, user_id)
    for field in _IDENTITY_FACTS:
        if field not in cleaned:
            continue
        value = cleaned[field]
        if value is None:
            await private_facts.forget_private(db, user_id, field, None)
        else:
            await _put_fact(db, user_id, current, field, None, value)
    if "card_last4s" not in cleaned:
        return
    cards = await _cards(db, user_id)
    digits = cleaned["card_last4s"]
    if digits is None:
        for card in cards:
            await private_facts.forget_private(db, user_id, "card_last4", card.id)
        return
    placed: set[str] = set()
    unmatched: list[str] = []
    for last4 in digits:
        card = next((c for c in cards if c.last4 == last4 and c.id not in placed), None)
        if card is None:
            unmatched.append(last4)
            continue
        placed.add(card.id)
        await _put_fact(db, user_id, current, "card_last4", card.id, last4, _card_label(card.name))
    blank = [c for c in cards if not c.last4 and c.id not in placed]
    if len(unmatched) == 1 and len(blank) == 1:
        card = blank[0]
        await _put_fact(
            db, user_id, current, "card_last4", card.id, unmatched[0], _card_label(card.name)
        )


async def load_identity(db: AsyncSession, user_id: str) -> Identity | None:
    """The decrypted identity for in-memory password derivation, or ``None`` when unset."""
    row = await _settings_row(db, user_id)
    data = _decode(row.statement_identity_encrypted if row else None, user_id)
    if not data:
        return None
    try:
        dob = date.fromisoformat(data["date_of_birth"]) if data.get("date_of_birth") else None
    except ValueError:
        dob = None
    return Identity(
        first_name=data.get("first_name"),
        last_name=data.get("last_name"),
        date_of_birth=dob,
        pan=data.get("pan"),
        card_last4s=tuple(data.get("card_last4s") or ()),
        mobile=data.get("mobile"),
    )


async def set_identity(db: AsyncSession, user_id: str, submitted: dict[str, Any]) -> bool:
    """Merge the submitted fields into the stored identity; ``True`` when anything is set.

    Only keys present in ``submitted`` change; ``None`` or ``""`` clears a field.
    Every field is validated before anything is written, and a refusal names the
    field only. Saving puts the statements that were waiting on a password back to
    ``pending``: the new identity may open them.
    """
    unknown = set(submitted) - set(FIELDS)
    if unknown:
        raise InvalidIdentity("request")
    cleaned = {field: _CLEANERS[field](value) for field, value in submitted.items()}
    row = await _settings_row(db, user_id)
    if row is None:
        row = FinanceSettings(
            user_id=user_id,
            payday_day=DEFAULT_PAYDAY_DAY,
            buffer_minor=DEFAULT_BUFFER_MINOR,
            currency=DEFAULT_CURRENCY,
        )
        db.add(row)
    data = _decode(row.statement_identity_encrypted, user_id)
    for field, value in cleaned.items():
        if value is None:
            data.pop(field, None)
        else:
            data[field] = value
    row.statement_identity_encrypted = (
        encrypt_secret(json.dumps(data, sort_keys=True)) if data else None
    )
    await _sync_private_identity(db, user_id, cleaned)
    if cleaned and any(value is not None for value in cleaned.values()):
        await requeue_locked(db, user_id)
        await requeue_locked_loans(db, user_id)
        # The PAN may open a depository CAS that was waiting for a password.
        await db.execute(
            update(FinanceCasStatement)
            .where(
                FinanceCasStatement.user_id == user_id,
                FinanceCasStatement.status.in_(("needs_password", "wrong_password")),
            )
            .values(status="pending", attempts=0, note=None)
        )
    await db.flush()
    write_effect(EffectResource.finance)
    return bool(data)


async def requeue_locked(db: AsyncSession, user_id: str, account_id: str | None = None) -> None:
    """Put locked or unreadable card statements back to ``pending`` (all, or one card's)."""
    statement = update(FinanceCardStatement).where(
        FinanceCardStatement.user_id == user_id,
        FinanceCardStatement.status.in_(_RETRY_ON_SECRET),
    )
    if account_id is not None:
        statement = statement.where(FinanceCardStatement.account_id == account_id)
    await db.execute(statement.values(status="pending", attempts=0, note=None))


async def requeue_locked_loans(
    db: AsyncSession, user_id: str, account_id: str | None = None
) -> None:
    """Put locked or unreadable loan reports back to ``pending`` (all, or one loan's)."""
    statement = update(FinanceLoanReport).where(
        FinanceLoanReport.user_id == user_id,
        FinanceLoanReport.status.in_(_RETRY_ON_SECRET),
    )
    if account_id is not None:
        statement = statement.where(FinanceLoanReport.account_id == account_id)
    await db.execute(statement.values(status="pending", attempts=0, note=None))


async def set_statement_password(
    db: AsyncSession,
    user_id: str,
    account_id: str,
    password: Any,
    *,
    kinds: tuple[str, ...] = PASSWORD_KINDS,
) -> bool | None:
    """Store (or clear) one card's or loan's own password; ``None`` when it is not the
    owner's account of one of ``kinds``.

    The password is kept exactly as typed. Saving it retries that account's waiting
    card statements or loan reports; there is no other retry.
    """
    if password is not None and (not isinstance(password, str) or len(password) > PASSWORD_MAX):
        raise InvalidIdentity("password")
    account = (
        await db.execute(
            select(FinanceAccount).where(
                FinanceAccount.user_id == user_id,
                FinanceAccount.id == account_id,
                FinanceAccount.kind.in_(kinds),
            )
        )
    ).scalar_one_or_none()
    if account is None:
        return None
    stored = bool(password) and bool(password.strip())
    account.statement_password_encrypted = encrypt_secret(password) if stored else None
    # Capture reads the private fact: the account's ``statement_password``.
    if stored:
        current = await private_facts.private_values(db, user_id)
        await _put_fact(
            db,
            user_id,
            current,
            "statement_password",
            account.id,
            password,
            f"{account.name} statement password",
        )
    else:
        await private_facts.forget_private(db, user_id, "statement_password", account.id)
    if stored:
        if account.kind == "loan":
            await requeue_locked_loans(db, user_id, account_id)
        else:
            await requeue_locked(db, user_id, account_id)
    await db.flush()
    write_effect(EffectResource.finance)
    return stored


async def set_card_password(
    db: AsyncSession, user_id: str, account_id: str, password: Any
) -> bool | None:
    """Store (or clear) one card's statement password; ``None`` when it is not the owner's card."""
    return await set_statement_password(db, user_id, account_id, password, kinds=("credit_card",))


def statement_password(account: FinanceAccount, user_id: str) -> str | None:
    """A card's or loan's own decrypted password, for in-memory PDF opening only."""
    if not account.statement_password_encrypted:
        return None
    try:
        return decrypt_secret(account.statement_password_encrypted)
    except Exception:  # noqa: BLE001 - a rotated secret reads as "no password"
        logger.warning("finance statement password cannot be decrypted user=%s", user_id)
        return None


card_password = statement_password
