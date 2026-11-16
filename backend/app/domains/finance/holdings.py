"""Holdings: what the owner holds, as of the last CAS statement (#359).

Holdings are read from statements, never priced live, and never counted in
spending, Available or Invested (Invested is money put in this month; a Holding
is what is held). The snapshot is per **scope** (``cas.scope_of``): the newest
depository CAS (NSDL/CDSL) owns the demat + folio rows, the newest registrar CAS
(CAMS/KFintech) owns its folio rows. A newer statement of a scope replaces that
scope's rows wholesale; an older one changes nothing.

Both scopes list mutual-fund folios, so the read de-duplicates by
(ISIN, folio/demat account), keeping the row from the newer statement: one fund
held in one folio is counted once however many statements mention it.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.capture.cas import CAS_SCOPES, scope_of
from app.domains.finance.capture.cas_parser import ParsedHolding
from app.domains.finance.capture.models import FinanceCasStatement
from app.domains.finance.models import FinanceHolding
from app.domains.finance.schemas import HoldingResponse, HoldingSource, HoldingsResponse

KIND_ORDER = ("equity", "etf", "mutual_fund", "bond", "other")


def _scope_kinds(cas_kind: str) -> list[str]:
    scope = scope_of(cas_kind)
    return [kind for kind, value in CAS_SCOPES.items() if value == scope]


async def current_statement(
    db: AsyncSession, user_id: str, cas_kind: str, *, exclude_id: str | None = None
) -> FinanceCasStatement | None:
    """The ``ok`` statement that owns the holdings of ``cas_kind``'s scope."""
    statement = (
        select(FinanceCasStatement)
        .where(
            FinanceCasStatement.user_id == user_id,
            FinanceCasStatement.status == "ok",
            FinanceCasStatement.cas_kind.in_(_scope_kinds(cas_kind)),
        )
        .order_by(FinanceCasStatement.as_of.desc(), FinanceCasStatement.received_at.desc())
    )
    if exclude_id:
        statement = statement.where(FinanceCasStatement.id != exclude_id)
    return (await db.execute(statement.limit(1))).scalars().first()


def _is_newer(candidate: FinanceCasStatement, current: FinanceCasStatement) -> bool:
    if current.as_of is None or candidate.as_of is None:
        return candidate.as_of is not None
    if candidate.as_of != current.as_of:
        return candidate.as_of > current.as_of
    # The same valuation date (a re-sent statement): the later email wins.
    if candidate.received_at and current.received_at:
        return candidate.received_at >= current.received_at
    return True


async def replace_snapshot(
    db: AsyncSession,
    user_id: str,
    statement: FinanceCasStatement,
    holdings: Iterable[ParsedHolding],
) -> bool:
    """Make ``statement`` its scope's snapshot, or mark it superseded.

    Returns ``True`` when the holdings were replaced. Runs inside the caller's
    write transaction; owner-scoped throughout.
    """
    if statement.user_id != user_id or statement.as_of is None:
        raise ValueError("statement is not this owner's or has no date")
    current = await current_statement(db, user_id, statement.cas_kind, exclude_id=statement.id)
    if current is not None and not _is_newer(statement, current):
        statement.status = "superseded"
        statement.note = "An equal or newer statement already holds these holdings."
        await db.flush()
        return False

    previous = (
        (
            await db.execute(
                select(FinanceCasStatement).where(
                    FinanceCasStatement.user_id == user_id,
                    FinanceCasStatement.status == "ok",
                    FinanceCasStatement.cas_kind.in_(_scope_kinds(statement.cas_kind)),
                    FinanceCasStatement.id != statement.id,
                )
            )
        )
        .scalars()
        .all()
    )
    previous_ids = [row.id for row in previous]
    if previous_ids:
        await db.execute(
            delete(FinanceHolding).where(
                FinanceHolding.user_id == user_id,
                FinanceHolding.statement_id.in_(previous_ids),
            )
        )
        for row in previous:
            row.status = "superseded"
            row.note = "Replaced by a newer statement."
    await db.execute(
        delete(FinanceHolding).where(
            FinanceHolding.user_id == user_id, FinanceHolding.statement_id == statement.id
        )
    )
    rows = list(holdings)
    for holding in rows:
        db.add(
            FinanceHolding(
                user_id=user_id,
                statement_id=statement.id,
                source_record_id=statement.source_record_id,
                cas_kind=statement.cas_kind,
                name=holding.name,
                isin=holding.isin,
                kind=holding.kind,
                units=format(holding.units, "f"),
                price=format(holding.price, "f") if holding.price is not None else None,
                value_minor=holding.value_minor,
                account_ref=holding.account_ref,
                as_of=statement.as_of,
            )
        )
    statement.status = "ok"
    statement.holdings_count = len(rows)
    statement.total_value_minor = sum(holding.value_minor for holding in rows)
    await db.flush()
    return True


# --- Read ---------------------------------------------------------------------


async def list_holdings(db: AsyncSession, user_id: str) -> list[FinanceHolding]:
    """The owner's current holdings, one per instrument and account.

    Newest valuation first, then the later email (a tie must not be arbitrary),
    so a folio both scopes list is taken from the more recent statement.
    """
    result = await db.execute(
        select(FinanceHolding)
        .join(FinanceCasStatement, FinanceCasStatement.id == FinanceHolding.statement_id)
        .where(FinanceHolding.user_id == user_id, FinanceCasStatement.user_id == user_id)
        .order_by(
            FinanceHolding.as_of.desc(),
            FinanceCasStatement.received_at.desc(),
            FinanceHolding.value_minor.desc(),
        )
    )
    seen: set[tuple[str, str]] = set()
    kept: list[FinanceHolding] = []
    for row in result.scalars().all():
        if row.account_ref:
            key = (row.isin, row.account_ref)
            if key in seen:
                continue  # the same folio, already counted from a newer statement
            seen.add(key)
        kept.append(row)
    return kept


def _units(value: str) -> str:
    try:
        number = Decimal(value)
    except ArithmeticError:
        return value
    text = format(number, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


async def holdings_response(db: AsyncSession, user_id: str) -> HoldingsResponse:
    rows = await list_holdings(db, user_id)
    # The statements that hold the snapshot (one per scope), even when every
    # row of one was also listed, newer, by the other.
    current = await db.execute(
        select(FinanceCasStatement.cas_kind, FinanceCasStatement.as_of).where(
            FinanceCasStatement.user_id == user_id,
            FinanceCasStatement.status == "ok",
            FinanceCasStatement.as_of.is_not(None),
        )
    )
    sources: dict[str, date] = {}
    for kind, day in current.tuples().all():
        if kind not in sources or day > sources[kind]:
            sources[kind] = day
    rows.sort(key=lambda row: (KIND_ORDER.index(row.kind), -row.value_minor, row.name))
    return HoldingsResponse(
        as_of=max(sources.values()) if sources else None,
        total_value_minor=sum(row.value_minor for row in rows),
        sources=[
            HoldingSource(kind=kind, as_of=day)
            for kind, day in sorted(sources.items(), key=lambda item: item[1], reverse=True)
        ],
        holdings=[
            HoldingResponse(
                id=row.id,
                name=row.name,
                isin=row.isin,
                kind=row.kind,
                units=_units(row.units),
                value_minor=row.value_minor,
                as_of=row.as_of,
                source_kind=row.cas_kind,
            )
            for row in rows
        ],
    )
