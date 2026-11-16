"""Holdings: what the owner holds, as of the last CAS statement (#359).

Holdings are read from statements, never priced live, and never counted in
spending, Available or Invested (Invested is money put in this month; a Holding
is what is held). The snapshot is per **scope** (``cas.scope_of``): the newest
depository CAS (NSDL/CDSL) owns the demat + folio rows, the newest registrar CAS
(CAMS/KFintech) owns its folio rows. A newer statement of a scope replaces that
scope's rows wholesale; an older one changes nothing — unless the newer one
looks partial (not a whole-PAN statement, or rows it could not prove) *and*
drops more than half the rows or value: then it is ``suspect`` and the
previous snapshot stays.

Both scopes list the same non-demat fund folios, so the read combines them by
age: when the depository statement is newer it covers every folio for the PAN
and the registrar's rows are left out entirely; when the registrar statement is
newer its folios stand in for the depository's folio section (demat rows stay).
Within the result, one (ISIN, folio number) is counted once.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.capture.cas import CAS_SCOPES, scope_of
from app.domains.finance.capture.cas_parser import ParsedHolding, folio_base
from app.domains.finance.capture.models import FinanceCasStatement
from app.domains.finance.models import HOLDING_KINDS, FinanceHolding
from app.domains.finance.schemas import (
    HoldingKindTotal,
    HoldingResponse,
    HoldingSource,
    HoldingsResponse,
    HoldingsSummary,
)

KIND_ORDER = HOLDING_KINDS
# A partial-looking statement may not shrink a scope below this share.
SUSPECT_SHRINK = Decimal("0.5")
# Statements whose rows the read may show: current ones, and ones re-queued by
# ``tools cas-requeue`` that still hold rows until they are re-read.
_ROW_STATUSES = ("ok", "pending")
SUMMARY_TOP = 5


def _scope_kinds(cas_kind: str) -> list[str]:
    scope = scope_of(cas_kind)
    return [kind for kind, value in CAS_SCOPES.items() if value == scope]


def _age(as_of: date | None, received_at: datetime | None) -> tuple[date, datetime]:
    return (as_of or date.min, received_at or datetime.min)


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


def _shrinks(current: FinanceCasStatement, rows: list[ParsedHolding]) -> bool:
    if not current.holdings_count:
        return False
    fewer = Decimal(len(rows)) < Decimal(current.holdings_count) * SUSPECT_SHRINK
    value = sum(row.value_minor for row in rows)
    cheaper = Decimal(value) < Decimal(current.total_value_minor or 0) * SUSPECT_SHRINK
    return fewer or cheaper


async def _delete_rows(db: AsyncSession, user_id: str, statement_ids: list[str]) -> None:
    if statement_ids:
        await db.execute(
            delete(FinanceHolding).where(
                FinanceHolding.user_id == user_id,
                FinanceHolding.statement_id.in_(statement_ids),
            )
        )


async def replace_snapshot(
    db: AsyncSession,
    user_id: str,
    statement: FinanceCasStatement,
    holdings: Iterable[ParsedHolding],
    *,
    full: bool = True,
    unparsed: int = 0,
) -> str:
    """Make ``statement`` its scope's snapshot: ``ok`` | ``superseded`` | ``suspect``.

    Runs inside the caller's write transaction; owner-scoped throughout.
    """
    if statement.user_id != user_id or statement.as_of is None:
        raise ValueError("statement is not this owner's or has no date")
    rows = list(holdings)
    current = await current_statement(db, user_id, statement.cas_kind, exclude_id=statement.id)
    if current is not None and _age(statement.as_of, statement.received_at) < _age(
        current.as_of, current.received_at
    ):
        await _delete_rows(db, user_id, [statement.id])
        statement.status = "superseded"
        statement.note = "A newer statement already holds these holdings."
        await db.flush()
        return "superseded"
    if current is not None and (not full or unparsed) and _shrinks(current, rows):
        await _delete_rows(db, user_id, [statement.id])
        statement.status = "suspect"
        statement.note = "Looks partial; the previous holdings were kept."
        await db.flush()
        return "suspect"

    others = (
        (
            await db.execute(
                select(FinanceCasStatement).where(
                    FinanceCasStatement.user_id == user_id,
                    FinanceCasStatement.status.in_(_ROW_STATUSES),
                    FinanceCasStatement.cas_kind.in_(_scope_kinds(statement.cas_kind)),
                    FinanceCasStatement.id != statement.id,
                )
            )
        )
        .scalars()
        .all()
    )
    await _delete_rows(db, user_id, [row.id for row in others] + [statement.id])
    for row in others:
        if row.status == "ok":
            row.status = "superseded"
            row.note = "Replaced by a newer statement."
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
                holding_form=holding.holding_form,
                as_of=statement.as_of,
            )
        )
    statement.status = "ok"
    statement.holdings_count = len(rows)
    statement.total_value_minor = sum(holding.value_minor for holding in rows)
    await db.flush()
    return "ok"


# --- Read ---------------------------------------------------------------------


async def list_holdings(db: AsyncSession, user_id: str) -> list[FinanceHolding]:
    """The owner's current holdings, one per instrument and account (see module doc)."""
    result = await db.execute(
        select(FinanceHolding, FinanceCasStatement.as_of, FinanceCasStatement.received_at)
        .join(FinanceCasStatement, FinanceCasStatement.id == FinanceHolding.statement_id)
        .where(
            FinanceHolding.user_id == user_id,
            FinanceCasStatement.user_id == user_id,
            FinanceCasStatement.status.in_(_ROW_STATUSES),
        )
        .order_by(
            FinanceCasStatement.as_of.desc(),
            FinanceCasStatement.received_at.desc(),
            FinanceHolding.value_minor.desc(),
        )
    )
    rows = result.tuples().all()
    newest: dict[str, tuple[date, datetime]] = {}
    for holding, as_of, received_at in rows:
        scope = scope_of(holding.cas_kind)
        newest[scope] = max(newest.get(scope, _age(None, None)), _age(as_of, received_at))
    depository, rta = newest.get("depository"), newest.get("rta")

    def shown(holding: FinanceHolding) -> bool:
        scope = scope_of(holding.cas_kind)
        if depository is None or rta is None:
            return True
        if depository >= rta:
            return scope != "rta"  # the depository CAS covers every folio for the PAN
        return not (scope == "depository" and holding.holding_form == "folio")

    seen: set[tuple[str, str]] = set()
    kept: list[FinanceHolding] = []
    for holding, _, _ in rows:
        if not shown(holding):
            continue
        base = folio_base(holding.account_ref)
        if base:
            key = (holding.isin, base)
            if key in seen:
                continue
            seen.add(key)
        kept.append(holding)
    return kept


def _units(value: str) -> str:
    try:
        number = Decimal(value)
    except ArithmeticError:
        return value
    text = format(number, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _response(row: FinanceHolding) -> HoldingResponse:
    return HoldingResponse(
        id=row.id,
        name=row.name,
        isin=row.isin,
        kind=row.kind,
        units=_units(row.units),
        value_minor=row.value_minor,
        as_of=row.as_of,
        source_kind=row.cas_kind,
    )


async def _sources(db: AsyncSession, user_id: str) -> list[HoldingSource]:
    current = await db.execute(
        select(FinanceCasStatement.cas_kind, FinanceCasStatement.as_of).where(
            FinanceCasStatement.user_id == user_id,
            FinanceCasStatement.status.in_(_ROW_STATUSES),
            FinanceCasStatement.holdings_count > 0,
            FinanceCasStatement.as_of.is_not(None),
        )
    )
    sources: dict[str, date] = {}
    for kind, day in current.tuples().all():
        if kind not in sources or day > sources[kind]:
            sources[kind] = day
    return [
        HoldingSource(kind=kind, as_of=day)
        for kind, day in sorted(sources.items(), key=lambda item: item[1], reverse=True)
    ]


async def holdings_response(db: AsyncSession, user_id: str) -> HoldingsResponse:
    rows = await list_holdings(db, user_id)
    rows.sort(key=lambda row: (KIND_ORDER.index(row.kind), -row.value_minor, row.name))
    sources = await _sources(db, user_id)
    return HoldingsResponse(
        as_of=max((source.as_of for source in sources), default=None),
        total_value_minor=sum(row.value_minor for row in rows),
        sources=sources,
        holdings=[_response(row) for row in rows],
    )


async def holdings_summary(db: AsyncSession, user_id: str) -> HoldingsSummary:
    """The Assistant's view: totals by kind and the largest few, not the whole list."""
    snapshot = await holdings_response(db, user_id)
    by_kind: dict[str, HoldingKindTotal] = {}
    for row in snapshot.holdings:
        total = by_kind.setdefault(
            row.kind, HoldingKindTotal(kind=row.kind, value_minor=0, count=0)
        )
        total.value_minor += row.value_minor
        total.count += 1
    top = sorted(snapshot.holdings, key=lambda row: -row.value_minor)[:SUMMARY_TOP]
    return HoldingsSummary(
        as_of=snapshot.as_of,
        total_value_minor=snapshot.total_value_minor,
        count=len(snapshot.holdings),
        sources=snapshot.sources,
        by_kind=[by_kind[kind] for kind in KIND_ORDER if kind in by_kind],
        top=top,
    )
