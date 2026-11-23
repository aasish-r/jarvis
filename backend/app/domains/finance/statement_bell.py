"""Locked statements in the bell: ``statement_unlock`` items (#543).

What every locked card statement, loan report and CAS waits on (its ``waiting_on``
column, ``capture/unlock_contract.WaitingOn``) is mirrored into ``Suggestion`` rows:

- **one item per missing fact**, keyed ``field:scope``, however many statements
  wait on it ("Your date of birth: your Bajaj Finserv loan statement opens with
  it"), answered by ``POST /api/finance/unlock/fact``;
- **one item per locked account (or CAS scope)** once every format failed with all
  its facts known, carrying the formats tried (labels, sources and the facts used,
  named only) for the explanation (AC13), answered by
  ``POST /api/finance/unlock/password``.

A locked statement with no ``waiting_on`` (one locked before #543) asks for its
account's password, as it always did.

A reconcile, not an event log: an item resolves itself (``approved``,
``resolved_by: system``) once nothing waits on it, re-opens if the need comes back,
and is never re-raised after the owner dismissed it. No item holds a value, a
password or a statement figure, and none ever opens a chat.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance.capture import trust
from app.domains.finance.capture.cas import scope_of
from app.domains.finance.capture.models import (
    FinanceCardStatement,
    FinanceCasStatement,
    FinanceLoanReport,
    FinanceSourceRecord,
)
from app.domains.finance.capture.unlock_contract import (
    StatementUnlockFactData,
    StatementUnlockPasswordData,
    TriedFormat,
    WaitingOnFact,
    WaitingOnPassword,
    WaitingStatement,
    fact_key,
    parse_waiting_on,
)
from app.domains.finance.models import FinanceAccount
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.statement_unlock import STATEMENT_UNLOCK

RESOLVED_BY_SYSTEM = "system"

# A statement still waits while locked, or while requeued but not yet read again.
LOCKED_STATUSES = ("needs_password", "wrong_password")
_WAITING_STATUSES = (*LOCKED_STATUSES, "pending")

CAS_NAMES = {"nsdl": "NSDL", "cdsl": "CDSL", "cams": "CAMS", "kfintech": "KFintech"}
CAS_SCOPE_NAMES = {"cas:depository": "NSDL / CDSL", "cas:rta": "CAMS / KFintech"}
FACT_LABELS = {
    "first_name": "Your first name",
    "last_name": "Your last name",
    "date_of_birth": "Your date of birth",
    "pan": "Your PAN",
    "mobile": "Your mobile number",
    "card_last4": "Your card's last 4 digits",
    "customer_id": "Your customer ID",
}


@dataclass
class Waiting:
    """One statement that waits, and on what (never a value)."""

    kind: str  # card | loan | cas
    statement_id: str
    status: str
    name: str  # "HDFC Regalia card statement", "Bajaj Finserv loan statement", "NSDL CAS"
    account_id: str | None
    account_name: str | None
    issuer: str
    cas_scope: str | None
    need: WaitingOnFact | WaitingOnPassword
    institution: str | None = None  # the customer-ID scope, as the unlock resolver uses it

    @property
    def statement(self) -> WaitingStatement:
        return WaitingStatement(
            kind=self.kind,  # type: ignore[arg-type]
            statement_id=self.statement_id,
            account_id=self.account_id,
            name=self.name,
        )


@dataclass
class _Want:
    key: str
    data: StatementUnlockFactData | StatementUnlockPasswordData
    statuses: list[str] = field(default_factory=list)


def cas_scope_of(cas_kind: str) -> str:
    """A CAS kind's private ``statement_password`` scope (``cas:depository`` / ``cas:rta``)."""
    return f"cas:{scope_of(cas_kind)}"


def _card_name(account: FinanceAccount | None, record: FinanceSourceRecord | None, issuer: str):
    if account is not None:
        return f"{account.name} statement"
    institution = trust.institution_for_domain(record.dkim_domain) if record else None
    return f"{institution or issuer.upper()} card statement"


async def waiting_statements(db: AsyncSession, user_id: str) -> list[Waiting]:
    """Every statement of the owner that waits on a fact or a password.

    A locked row without ``waiting_on`` (locked before #543) waits on its account's
    (or CAS scope's) password. A ``pending`` row waits only while it still carries a
    ``waiting_on`` (requeued after an answer, not read again yet). Statements of an
    archived account, and locked cards or loans with no account, are left out.
    """
    out: list[Waiting] = []
    cards = await db.execute(
        select(FinanceCardStatement, FinanceAccount, FinanceSourceRecord)
        .outerjoin(FinanceAccount, FinanceAccount.id == FinanceCardStatement.account_id)
        .outerjoin(
            FinanceSourceRecord, FinanceSourceRecord.id == FinanceCardStatement.source_record_id
        )
        .where(
            FinanceCardStatement.user_id == user_id,
            FinanceCardStatement.status.in_(_WAITING_STATUSES),
        )
        .order_by(FinanceCardStatement.received_at.desc(), FinanceCardStatement.created_at.desc())
    )
    for row, account, record in cards.tuples():
        need = _need(row.status, row.waiting_on, account_id=row.account_id)
        if need is None or (account is not None and account.is_archived):
            continue
        out.append(
            Waiting(
                kind="card",
                statement_id=row.id,
                status=row.status,
                name=_card_name(account, record, row.issuer),
                account_id=row.account_id,
                account_name=account.name if account is not None else None,
                issuer=row.issuer,
                cas_scope=None,
                need=need,
                institution=(trust.institution_for_domain(record.dkim_domain) if record else None)
                or (account.institution if account is not None else None)
                or None,
            )
        )
    loans = await db.execute(
        select(FinanceLoanReport, FinanceAccount)
        .outerjoin(FinanceAccount, FinanceAccount.id == FinanceLoanReport.account_id)
        .where(
            FinanceLoanReport.user_id == user_id,
            FinanceLoanReport.status.in_(_WAITING_STATUSES),
        )
        .order_by(FinanceLoanReport.received_at.desc(), FinanceLoanReport.created_at.desc())
    )
    for row, account in loans.tuples():
        need = _need(row.status, row.waiting_on, account_id=row.account_id)
        if need is None or (account is not None and account.is_archived):
            continue
        out.append(
            Waiting(
                kind="loan",
                statement_id=row.id,
                status=row.status,
                name=f"{row.lender} loan statement",
                account_id=row.account_id,
                account_name=account.name if account is not None else None,
                issuer=row.lender,
                cas_scope=None,
                need=need,
                institution=row.lender or None,
            )
        )
    cas = await db.execute(
        select(FinanceCasStatement)
        .where(
            FinanceCasStatement.user_id == user_id,
            FinanceCasStatement.status.in_(_WAITING_STATUSES),
        )
        .order_by(FinanceCasStatement.received_at.desc(), FinanceCasStatement.created_at.desc())
    )
    for row in cas.scalars():
        scope = cas_scope_of(row.cas_kind)
        need = _need(row.status, row.waiting_on, cas_scope=scope)
        if need is None:
            continue
        out.append(
            Waiting(
                kind="cas",
                statement_id=row.id,
                status=row.status,
                name=f"{CAS_NAMES.get(row.cas_kind, row.cas_kind.upper())} CAS",
                account_id=None,
                account_name=None,
                issuer="cas",
                cas_scope=scope,
                need=need,
            )
        )
    return out


def _need(
    status: str,
    stored: dict | None,
    *,
    account_id: str | None = None,
    cas_scope: str | None = None,
) -> WaitingOnFact | WaitingOnPassword | None:
    need = parse_waiting_on(stored)
    if need is not None:
        return need
    if status not in LOCKED_STATUSES or (account_id is None and cas_scope is None):
        return None
    # Locked before #543: its account's (or CAS scope's) password, as before.
    return WaitingOnPassword(account_id=account_id, cas_scope=cas_scope)  # type: ignore[arg-type]


async def fact_label(db: AsyncSession, field_name: str, scope: str | None) -> str:
    """The owner-facing, non-secret name of a fact ("Your date of birth")."""
    if field_name == "card_last4" and scope:
        account = await db.get(FinanceAccount, scope)
        if account is not None:
            return f"Your {account.name}'s last 4 digits"
    if field_name == "customer_id" and scope:
        return f"Your {scope} customer ID"
    return FACT_LABELS.get(field_name, field_name.replace("_", " "))


def _names(statements: list[WaitingStatement]) -> tuple[str, bool]:
    """``("your SBI Card statement", singular)`` or ``"... and 2 more"``."""
    names: list[str] = []
    for statement in statements:
        if statement.name not in names:
            names.append(statement.name)
    if len(names) == 1:
        return f"your {names[0]}", True
    return f"your {names[0]} and {len(names) - 1} more", False


def fact_body(data: StatementUnlockFactData) -> str:
    names, singular = _names(data.statements)
    if data.still_locked:
        return f"{data.label}: {names} still didn't open"
    return f"{data.label}: {names} {'opens' if singular else 'open'} with it"


def password_body(data: StatementUnlockPasswordData) -> str:
    if data.status == "wrong_password":
        return f"Statement password not accepted: {data.account_name}"
    if data.tried:
        return f"{data.account_name} statement didn't open with the format Jarvis tried"
    return f"Statement password needed: {data.account_name}"


def _merge_tried(into: list[TriedFormat], more: list[TriedFormat]) -> None:
    seen = {item.format_id for item in into}
    for item in more:
        if item.format_id not in seen:
            into.append(item)
            seen.add(item.format_id)


async def _wanted(db: AsyncSession, waiting: list[Waiting]) -> dict[tuple[str, str], _Want]:
    wants: dict[tuple[str, str], _Want] = {}
    for item in waiting:
        need = item.need
        if isinstance(need, WaitingOnFact):
            key = fact_key(need.field, need.scope)
            want = wants.get(("fact", key))
            if want is None:
                want = _Want(
                    key=key,
                    data=StatementUnlockFactData(
                        key=key,
                        field=need.field,
                        scope=need.scope,
                        label=await fact_label(db, need.field, need.scope),
                    ),
                )
                wants[("fact", key)] = want
        else:
            key = need.account_id or need.cas_scope or ""
            want = wants.get(("password", key))
            if want is None:
                if need.cas_scope is not None:
                    account_name = f"{CAS_SCOPE_NAMES.get(need.cas_scope, need.cas_scope)} CAS"
                    issuer = CAS_SCOPE_NAMES.get(need.cas_scope, need.cas_scope)
                    institution = None
                    kind = "cas"
                else:
                    account_name = item.account_name or item.name.removesuffix(" statement")
                    issuer = item.issuer
                    institution = item.institution
                    kind = item.kind
                want = _Want(
                    key=key,
                    data=StatementUnlockPasswordData(
                        key=key,
                        account_id=need.account_id,
                        cas_scope=need.cas_scope,
                        kind=kind,  # type: ignore[arg-type]
                        account_name=account_name,
                        issuer=issuer,
                        institution=institution,
                    ),
                )
                wants[("password", key)] = want
            _merge_tried(want.data.tried, need.tried)  # type: ignore[union-attr]
        want.statuses.append(item.status)
        if item.statement_id not in {s.statement_id for s in want.data.statements}:
            want.data.statements.append(item.statement)
    for want in wants.values():
        if isinstance(want.data, StatementUnlockPasswordData) and "wrong_password" in want.statuses:
            want.data.status = "wrong_password"
    return wants


def item_identity(item: Suggestion) -> tuple[str, str]:
    parsed = item.parsed_data or {}
    return str(parsed.get("need") or ""), str(parsed.get("key") or "")


def _owner_dismissed(item: Suggestion) -> bool:
    return (
        item.status == "dismissed"
        and (item.parsed_data or {}).get("resolved_by") != RESOLVED_BY_SYSTEM
    )


def _resolve(item: Suggestion, status: str) -> None:
    item.status = status
    item.resolved_at = datetime.now(UTC)
    item.parsed_data = {**(item.parsed_data or {}), "resolved_by": RESOLVED_BY_SYSTEM}


async def unlock_items(db: AsyncSession, user_id: str) -> list[Suggestion]:
    return list(
        (
            await db.execute(
                select(Suggestion)
                .where(Suggestion.user_id == user_id, Suggestion.type == STATEMENT_UNLOCK)
                .order_by(Suggestion.created_at, Suggestion.id)
            )
        )
        .scalars()
        .all()
    )


async def sync_statement_password_bell(db: AsyncSession, user_id: str) -> bool:
    """Reconcile the owner's ``statement_unlock`` items with what statements wait on."""
    wants = await _wanted(db, await waiting_statements(db, user_id))
    changed = False
    by_key: dict[tuple[str, str], Suggestion] = {}
    for item in await unlock_items(db, user_id):
        ident = item_identity(item)
        held = by_key.get(ident)
        if item.status == "pending":
            duplicate = held is not None and held.status == "pending"
            if ident not in wants or duplicate:
                _resolve(item, "dismissed" if duplicate else "approved")
                changed = True
                continue
            if held is None or not _owner_dismissed(held):
                by_key[ident] = item
        elif held is None or (held.status != "pending" and _owner_dismissed(item)):
            # One row per need; an owner's dismissal is never overridden.
            by_key[ident] = item

    for ident, want in wants.items():
        item = by_key.get(ident)
        if item is not None and _owner_dismissed(item):
            continue  # the owner's dismissal sticks
        data = want.data
        if isinstance(data, StatementUnlockFactData):
            # "Still didn't open" holds while the item stays open, never across a re-raise.
            data.still_locked = bool(
                item is not None
                and item.status == "pending"
                and (item.parsed_data or {}).get("still_locked")
            )
            body = fact_body(data)
        else:
            body = password_body(data)
        parsed: dict[str, Any] = data.model_dump(mode="json")
        if item is None:
            item = Suggestion(user_id=user_id, type=STATEMENT_UNLOCK, body_text="")
            db.add(item)
        if item.status != "pending" or item.body_text != body or item.parsed_data != parsed:
            item.status = "pending"
            item.resolved_at = None
            item.body_text = body
            item.parsed_data = parsed
            changed = True
    if changed:
        await db.flush()
        write_effect(EffectResource.suggestions)
    return changed


async def mark_still_locked(db: AsyncSession, user_id: str, key: str) -> bool:
    """After a saved fact was tried and nothing opened, its item says so (AC7)."""
    for item in await unlock_items(db, user_id):
        if item.status != "pending" or item_identity(item) != ("fact", key):
            continue
        data = StatementUnlockFactData.model_validate(item.parsed_data)
        if data.still_locked:
            return False
        data.still_locked = True
        item.parsed_data = data.model_dump(mode="json")
        item.body_text = fact_body(data)
        await db.flush()
        write_effect(EffectResource.suggestions)
        return True
    return False


__all__ = [
    "LOCKED_STATUSES",
    "RESOLVED_BY_SYSTEM",
    "Waiting",
    "cas_scope_of",
    "fact_label",
    "mark_still_locked",
    "sync_statement_password_bell",
    "waiting_statements",
]
