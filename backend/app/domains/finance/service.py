"""Finance domain service: the ledger, the itemised Available read and spending.

Every read and write is scoped by ``user_id``; every write declares the
``finance`` data effect through the typed seam. The expense primitive stores the
total paid plus **My share**, and only My share is aggregated. Task money is
finance-owned: the tasks domain is read through ``core.cross_domain_reads`` and
never imported for writing, so the two domains cannot disagree about who owns
what (ADR-0020, ADR-0054).

All day arithmetic goes through the user-local clock (ADR-0008); this module
never calls ``date.today()``.
"""

from __future__ import annotations

import logging
import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, case, exists, func, literal_column, or_, select, tuple_
from sqlalchemy import delete as sql_delete
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.cross_domain_reads import (
    find_owned_tasks_by_title,
    get_owned_task,
    open_tasks_dated_through,
)
from app.core.effects import EffectResource, write_effect
from app.core.time import today
from app.domains.finance import (
    bill_value,
    card_bills,
    money_values,
    places,
    recurring,
    salary,
    trips,
    windows,
)
from app.domains.finance.capture import fastag
from app.domains.finance.capture.evidence import gmail_message_url
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import (
    DEFAULT_BUFFER_MINOR,
    DEFAULT_CURRENCY,
    DEFAULT_HEADS,
    DEFAULT_PAYDAY_DAY,
    FAMILY,
    FAMILY_FLOWS,
    SPENDING_DIRECTIONS,
    TRANSACTION_DIRECTIONS,
    FinanceAccount,
    FinanceBill,
    FinanceDismissedSuggestion,
    FinanceHead,
    FinancePayeeRule,
    FinanceRuleUndo,
    FinanceSettings,
    FinanceTaskBudget,
    FinanceTransaction,
    FinanceValueLink,
)
from app.domains.finance.normalize import (
    normalize_place,
    normalize_tag,
    normalize_tags,
    payee_match_key,
)
from app.domains.finance.probably_spending import ProbablySpending, qualifies
from app.domains.finance.schemas import (
    AfterSalaryResponse,
    BillDueResponse,
    BillResponse,
    BillValue,
    EvidenceResponse,
    LinkedExpense,
    MonthHead,
    MonthPlatform,
    MonthResponse,
    MonthSpend,
    MonthTag,
    OverviewComponents,
    OverviewResponse,
    PlannedTaskResponse,
    RememberedValue,
    ReviewOption,
    SuggestedBill,
    TaskBudgetResponse,
    TransactionListResponse,
    TransactionResponse,
    TransactionUpdate,
    TrendHead,
    TrendMonth,
    TrendsResponse,
    ValueLinkResponse,
    WindowResponse,
    serialize_account,
    serialize_bill,
    serialize_transaction,
)

logger = logging.getLogger(__name__)

_SPENDING_DIRECTIONS = SPENDING_DIRECTIONS
_TOP_TAGS = 10
NO_HEAD = "none"
"""The ``head_id`` filter value that selects rows with no Head."""


def parse_directions(value: str | None) -> list[str] | None:
    """A comma-separated ``direction`` filter → its validated types.

    ``"expense,refund"`` is the Spending chip; one value is still a list of one.
    An unknown type is a ValueError rather than a silently empty result.
    """
    if value is None:
        return None
    directions = [part.strip() for part in value.split(",") if part.strip()]
    unknown = [part for part in directions if part not in TRANSACTION_DIRECTIONS]
    if unknown or not directions:
        allowed = ", ".join(TRANSACTION_DIRECTIONS)
        raise ValueError(f"Unknown type '{','.join(unknown) or value}'; use one of {allowed}.")
    return directions


# The types that say money came in; every other non-family type says it went out.
_INFLOW_DIRECTIONS = frozenset({"refund", "income"})
# The types a family payee rule may retype: never a refund (a merchant's money
# back) or an investment (a platform), whoever the payee is.
_FAMILY_RETYPABLE = frozenset({"expense", "income", "transfer", FAMILY})


def side_of_direction(direction: str, flow: str | None = None) -> str:
    """``in`` or ``out``: which way a row's money went (family carries its own)."""
    if direction == FAMILY:
        return flow if flow in FAMILY_FLOWS else "out"
    return "in" if direction in _INFLOW_DIRECTIONS else "out"


async def _family_flow(db: AsyncSession, user_id: str, transaction: FinanceTransaction) -> str:
    """The side a row keeps when it becomes family: the side of the type it had.

    Income and refunds came in; expenses and investments went out. A transfer
    does not say, so its email evidence decides (a credit leg came in); a
    transfer with no evidence is taken as sent.
    """
    if transaction.direction == FAMILY:
        return side_of_direction(FAMILY, transaction.flow)
    if transaction.direction == "transfer":
        from app.domains.finance.capture import own_money  # capture imports this module

        side = await own_money.side_of(db, user_id, transaction)
        if side in ("debit", "credit"):
            return "in" if side == "credit" else "out"
    return side_of_direction(transaction.direction)


_TRANSACTION_NON_NULLABLE = (
    "amount_minor",
    "my_share_minor",
    "direction",
    "one_off",
    "cashback",
    "occurred_on",
    "status",
)


def _utcnow() -> datetime:
    """The naive-UTC stamp the schema stores (SQLAlchemy hands it back naive)."""
    return datetime.now(UTC).replace(tzinfo=None)


def _clean_name(value: str | None) -> str:
    return (value or "").strip()


def _effect() -> None:
    write_effect(EffectResource.finance)


async def _sync_bell(db: AsyncSession, user_id: str) -> None:
    """Mark the owner's Money bell stale; it is reconciled once, before commit.

    Every write that can stage, answer, remove or re-key a question ends here,
    whichever path called it (Money, the Assistant, capture, a rule re-apply,
    pairing), so a bell item raises and resolves itself without each caller
    knowing about the bell (``review_bell``). Marking is a dict write: a capture
    pass staging hundreds of rows in one transaction pays for one reconcile.
    """
    from app.domains.finance.review_bell import mark_review_bell_stale

    mark_review_bell_stale(db, user_id)


async def _sync_card_name_bell(db: AsyncSession, user_id: str) -> None:
    """Name cards from their mail, then ask about the rest and resolve named ones (#563).

    Naming first: a card confirmed here whose statement names it is named, never
    asked about and then un-asked a sync later.
    """
    # Lazy: card_names builds on the capture package, which builds on this service.
    from app.domains.finance.card_names import run_naming_pass

    await run_naming_pass(db, user_id)


# --- Accounts -----------------------------------------------------------------


async def list_accounts(
    db: AsyncSession, user_id: str, *, include_archived: bool = False
) -> list[FinanceAccount]:
    statement = select(FinanceAccount).where(FinanceAccount.user_id == user_id)
    if not include_archived:
        statement = statement.where(FinanceAccount.is_archived.is_(False))
    result = await db.execute(statement.order_by(FinanceAccount.created_at, FinanceAccount.id))
    return list(result.scalars().all())


async def get_account(db: AsyncSession, user_id: str, account_id: str) -> FinanceAccount | None:
    result = await db.execute(
        select(FinanceAccount).where(
            FinanceAccount.user_id == user_id, FinanceAccount.id == account_id
        )
    )
    return result.scalar_one_or_none()


async def create_account(db: AsyncSession, user_id: str, data: dict) -> FinanceAccount:
    account = FinanceAccount(
        user_id=user_id,
        name=_clean_name(data.get("name")),
        kind=data["kind"],
        institution=_clean_name(data.get("institution")) or None,
        last4=(data.get("last4") or None),
        balance_minor=int(data.get("balance_minor", 0)),
        currency=data.get("currency") or "INR",
        # Only an automated caller (evidence discovery) passes ``discovered``;
        # an account the owner creates is confirmed by construction.
        discovered=bool(data.get("discovered", False)),
        # A stated balance is as of now unless the caller says when it was.
        balance_as_of=data.get("balance_as_of")
        or (_utcnow() if data.get("balance_minor") is not None else None),
    )
    db.add(account)
    await db.flush()
    if account.last4:
        # Lazy: the capture package builds on this service.
        from app.domains.finance.capture import own_money

        await own_money.reclassify_for_account(db, user_id, account)
    await _sync_card_name_bell(db, user_id)
    _effect()
    return account


_ACCOUNT_NON_NULLABLE = ("name", "kind", "balance_minor", "is_archived")


async def update_account(
    db: AsyncSession,
    user_id: str,
    account: FinanceAccount,
    data: dict,
    *,
    owner_edit: bool = True,
) -> FinanceAccount:
    """Correct an account. Any owner edit but archiving confirms a discovered account.

    A stated balance carries its ``balance_as_of``; when the owner types a new
    balance without one, it is as of now. Automated callers (an "available
    balance" line in an alert) pass ``owner_edit=False`` and their own
    ``balance_as_of`` so the account stays ``discovered`` until confirmed.

    The owner archiving an account ("not mine / not used") takes the rows Jarvis
    captured on it out of every total (:func:`_archive_rows`); restoring it brings
    exactly those back.
    """
    was_archived = account.is_archived
    for field in ("name", "kind", "institution", "last4", "balance_minor", "is_archived"):
        if field not in data:
            continue
        value = data[field]
        if field in _ACCOUNT_NON_NULLABLE and value is None:
            raise ValueError(f"An account's {field.replace('_', ' ')} cannot be blank.")
        if field == "name":
            value = _clean_name(value)
            if not value:
                raise ValueError("An account needs a name.")
        if field == "institution":
            value = _clean_name(value) or None
        setattr(account, field, value)
    if "balance_as_of" in data:
        account.balance_as_of = data["balance_as_of"]
    elif data.get("balance_minor") is not None:
        account.balance_as_of = _utcnow()
    was_discovered = account.discovered
    if data.get("discovered") is not None:
        account.discovered = bool(data["discovered"])
    elif owner_edit and set(data) - {"is_archived"}:
        # Any owner correction confirms a discovered account; archiving one
        # ("not mine / not used") is not a confirmation.
        account.discovered = False
    if owner_edit and was_discovered and not account.discovered and not account.is_archived:
        await _confirm_account(db, user_id, account)
    if owner_edit and account.is_archived != was_archived:
        await _archive_rows(db, user_id, account)
    await db.flush()
    await _sync_bell(db, user_id)
    await _sync_card_name_bell(db, user_id)
    # ``updated_at`` is a server-side onupdate column; refresh so the response
    # serializes it without a lazy load on an expired attribute.
    await db.refresh(account)
    _effect()
    return account


# --- Heads --------------------------------------------------------------------


_DEFAULT_HEAD_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "jarvis:finance:default-head")


def default_head_id(user_id: str, name: str) -> str:
    """The stable id of a seeded default Head for one owner.

    Deterministic ids matter because a read-path seed may be rolled back with
    its GET transaction: a later write re-seeds the same rows, and a Head id the
    owner saw in an earlier response still resolves.
    """
    return str(uuid.uuid5(_DEFAULT_HEAD_NAMESPACE, f"{user_id}:{name}"))


# The eight Heads every owner was seeded with before #352. An owner who still has
# exactly these seeded rows (deterministic ids, so they are not owner-made) and
# nothing referencing them is moved to the current defaults on the next read.
_LEGACY_DEFAULT_HEADS = frozenset(
    {
        "Fuel",
        "Groceries",
        "Dining",
        "Rent",
        "Utilities",
        "Shopping",
        "Subscriptions",
        "Car service",
    }
)


async def _replace_untouched_legacy_heads(
    db: AsyncSession, user_id: str, existing: Sequence
) -> bool:
    """Delete an untouched legacy default set so the caller seeds the new one.

    Returns True only when every existing Head is a legacy default with its seeded
    id and no transaction, Bill, task plan, payee rule or capture candidate points
    at any of them; anything the owner made, renamed or used is left alone.
    """
    names = {name for _id, name in existing}
    if names != _LEGACY_DEFAULT_HEADS or len(existing) != len(_LEGACY_DEFAULT_HEADS):
        return False
    if any(head_id != default_head_id(user_id, name) for head_id, name in existing):
        return False
    ids = [head_id for head_id, _name in existing]
    for column in (
        FinanceTransaction.head_id,
        FinanceBill.head_id,
        FinanceTaskBudget.planned_head_id,
        FinancePayeeRule.head_id,
        FinanceCaptureCandidate.suggested_head_id,
    ):
        if await db.scalar(select(exists().where(column.in_(ids)))):
            return False
    await db.execute(FinanceHead.__table__.delete().where(FinanceHead.id.in_(ids)))
    return True


async def ensure_default_heads(db: AsyncSession, user_id: str) -> list[FinanceHead]:
    """Seed the starting Heads once per owner; never re-seed.

    Seeding is a lazy write on the first Money read *and* the first Expense
    write. Once any Head row exists — including an archived one — the defaults
    are never inserted again, so archiving every Head cannot collide with the
    unique constraint. The insert is an idempotent upsert keyed by
    ``(user_id, name)``, so two concurrent first uses cannot 500; a read path
    must not commit, and deterministic ids keep a rolled-back seed harmless.
    """
    existing = (
        await db.execute(
            select(FinanceHead.id, FinanceHead.name).where(FinanceHead.user_id == user_id)
        )
    ).all()
    if existing and not await _replace_untouched_legacy_heads(db, user_id, existing):
        return await list_heads(db, user_id, seed=False)
    rows = [
        {
            "id": default_head_id(user_id, name),
            "user_id": user_id,
            "name": name,
            "sort_order": index,
            "is_archived": False,
        }
        for index, name in enumerate(DEFAULT_HEADS)
    ]
    await db.execute(
        sqlite_insert(FinanceHead)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["user_id", "name"])
    )
    await db.flush()
    return await list_heads(db, user_id, seed=False)


async def list_heads(
    db: AsyncSession, user_id: str, *, include_archived: bool = False, seed: bool = True
) -> list[FinanceHead]:
    if seed:
        await ensure_default_heads(db, user_id)
    statement = select(FinanceHead).where(FinanceHead.user_id == user_id)
    if not include_archived:
        statement = statement.where(FinanceHead.is_archived.is_(False))
    result = await db.execute(statement.order_by(FinanceHead.sort_order, FinanceHead.name))
    return list(result.scalars().all())


async def get_head(db: AsyncSession, user_id: str, head_id: str) -> FinanceHead | None:
    result = await db.execute(
        select(FinanceHead).where(FinanceHead.user_id == user_id, FinanceHead.id == head_id)
    )
    return result.scalar_one_or_none()


async def _find_head_by_name(db: AsyncSession, user_id: str, name: str) -> FinanceHead | None:
    result = await db.execute(
        select(FinanceHead).where(
            FinanceHead.user_id == user_id,
            func.lower(FinanceHead.name) == name.lower(),
        )
    )
    return result.scalar_one_or_none()


async def create_head(
    db: AsyncSession, user_id: str, name: str, *, sort_order: int | None = None
) -> FinanceHead:
    cleaned = _clean_name(name)
    if not cleaned:
        raise ValueError("A Head needs a name.")
    if await _find_head_by_name(db, user_id, cleaned) is not None:
        raise ValueError(f"A Head named '{cleaned}' already exists.")
    if sort_order is None:
        highest = await db.execute(
            select(func.max(FinanceHead.sort_order)).where(FinanceHead.user_id == user_id)
        )
        sort_order = int(highest.scalar_one_or_none() or 0) + 1
    head = FinanceHead(user_id=user_id, name=cleaned, sort_order=sort_order)
    db.add(head)
    await db.flush()
    _effect()
    return head


async def update_head(db: AsyncSession, user_id: str, head: FinanceHead, data: dict) -> FinanceHead:
    if "name" in data and data["name"] is not None:
        cleaned = _clean_name(data["name"])
        if not cleaned:
            raise ValueError("A Head needs a name.")
        existing = await _find_head_by_name(db, user_id, cleaned)
        if existing is not None and existing.id != head.id:
            raise ValueError(f"A Head named '{cleaned}' already exists.")
        head.name = cleaned
    if data.get("sort_order") is not None:
        head.sort_order = int(data["sort_order"])
    if data.get("is_archived") is not None:
        head.is_archived = bool(data["is_archived"])
    await db.flush()
    await db.refresh(head)
    _effect()
    return head


async def resolve_head(
    db: AsyncSession,
    user_id: str,
    *,
    head_id: str | None = None,
    name: str | None = None,
    create: bool = True,
) -> FinanceHead | None:
    """Resolve a Head by id or name; optionally create it inline by name."""
    if head_id:
        head = await get_head(db, user_id, head_id)
        if head is None:
            raise ValueError(f"Head '{head_id}' was not found.")
        return head
    cleaned = _clean_name(name)
    if not cleaned:
        return None
    head = await _find_head_by_name(db, user_id, cleaned)
    if head is None and create:
        head = await create_head(db, user_id, cleaned)
    return head


# --- Settings -----------------------------------------------------------------


async def get_settings(db: AsyncSession, user_id: str) -> FinanceSettings:
    """The owner's settings, or an unsaved defaults row when never written.

    A read never creates a row (the #297 concurrency lesson); the defaults are
    explicit so a fresh owner's Available is correct before Settings is saved.
    """
    result = await db.execute(select(FinanceSettings).where(FinanceSettings.user_id == user_id))
    settings = result.scalar_one_or_none()
    if settings is not None:
        return settings
    return FinanceSettings(
        user_id=user_id,
        payday_day=DEFAULT_PAYDAY_DAY,
        buffer_minor=DEFAULT_BUFFER_MINOR,
        currency=DEFAULT_CURRENCY,
    )


async def update_settings(db: AsyncSession, user_id: str, data: dict) -> FinanceSettings:
    result = await db.execute(select(FinanceSettings).where(FinanceSettings.user_id == user_id))
    settings = result.scalar_one_or_none()
    if settings is None:
        settings = FinanceSettings(
            user_id=user_id,
            payday_day=DEFAULT_PAYDAY_DAY,
            buffer_minor=DEFAULT_BUFFER_MINOR,
            currency=DEFAULT_CURRENCY,
        )
        db.add(settings)
    for field in ("payday_day", "buffer_minor", "currency"):
        if data.get(field) is not None:
            setattr(settings, field, data[field])
    home_changed = data.get("home_city") is not None
    if home_changed:
        # "" clears the override; a name is stored as the gazetteer city when known.
        text = " ".join(str(data["home_city"]).split())
        settings.home_city = (places.canonical_city(text) or text.title())[:120] if text else None
    await db.flush()
    await db.refresh(settings)
    if home_changed:
        await retrip_owner(db, user_id)
    _effect()
    return settings


async def inferred_home_city(db: AsyncSession, user_id: str) -> str | None:
    return await trips.inferred_home_city(db, user_id, await today(db, user_id))


async def retrip_owner(db: AsyncSession, user_id: str) -> int:
    """Re-derive the owner's trip tags (idempotent; see ``trips.recompute``)."""
    return await trips.recompute(db, user_id, await today(db, user_id))


# --- Bills --------------------------------------------------------------------


async def list_bills(
    db: AsyncSession, user_id: str, *, include_inactive: bool = False
) -> list[FinanceBill]:
    statement = select(FinanceBill).where(FinanceBill.user_id == user_id)
    if not include_inactive:
        statement = statement.where(FinanceBill.is_active.is_(True))
    result = await db.execute(statement.order_by(FinanceBill.due_on, FinanceBill.name))
    return list(result.scalars().all())


async def list_bill_responses(
    db: AsyncSession, user_id: str, *, include_inactive: bool = False
) -> list[BillResponse]:
    day = await today(db, user_id)
    bills = await list_bills(db, user_id, include_inactive=include_inactive)
    return [await bill_response(db, user_id, bill, day) for bill in bills]


async def bill_response(
    db: AsyncSession, user_id: str, bill: FinanceBill, day: date
) -> BillResponse:
    """A Bill as the wire shows it, with its current cycle's attached payment."""
    next_due_on = windows.bill_next_due(bill.due_on, bill.recurrence, day)
    payments = await bill_cycle_payments(db, user_id, bill, occurrence=next_due_on, through=day)
    return serialize_bill(
        bill,
        today=day,
        next_due_on=next_due_on,
        paid_on=payments[-1].occurred_on if payments else None,
        value=await bill_value_for(
            db, user_id, bill, occurrence=next_due_on, through=day, payments=payments
        ),
    )


# --- Value links and the Bill value ledger (#520) -----------------------------


def _value_link_response(link: FinanceValueLink, bill_name: str) -> ValueLinkResponse:
    return ValueLinkResponse(
        id=link.id,
        bill_id=link.bill_id,
        bill_name=bill_name,
        transaction_id=link.transaction_id,
        kind=link.kind,  # type: ignore[arg-type]
        amount_minor=link.amount_minor,
        occurred_on=link.occurred_on,
        note=link.note,
        derived=False,
    )


async def _live_value_links(
    db: AsyncSession, user_id: str, *, bill_id: str | None = None, transaction_id: str | None = None
) -> list[FinanceValueLink]:
    """The owner's manual links, leaving out a soft-deleted link or Expense."""
    statement = (
        select(FinanceValueLink)
        .outerjoin(FinanceTransaction, FinanceTransaction.id == FinanceValueLink.transaction_id)
        .where(
            FinanceValueLink.user_id == user_id,
            FinanceValueLink.deleted_at.is_(None),
            or_(FinanceValueLink.transaction_id.is_(None), FinanceTransaction.deleted_at.is_(None)),
        )
        .order_by(FinanceValueLink.occurred_on, FinanceValueLink.created_at)
    )
    if bill_id is not None:
        statement = statement.where(FinanceValueLink.bill_id == bill_id)
    if transaction_id is not None:
        statement = statement.where(FinanceValueLink.transaction_id == transaction_id)
    return list((await db.execute(statement)).scalars().all())


async def get_transaction_value_link(
    db: AsyncSession, user_id: str, transaction: FinanceTransaction
) -> ValueLinkResponse | None:
    """The Bill this Expense saved or earned with (at most one per Expense)."""
    links = await _live_value_links(db, user_id, transaction_id=transaction.id)
    if not links:
        return None
    bill = await get_bill(db, user_id, links[-1].bill_id)
    return _value_link_response(links[-1], bill.name if bill else "")


async def set_transaction_value_link(
    db: AsyncSession,
    user_id: str,
    transaction: FinanceTransaction,
    *,
    bill: FinanceBill,
    kind: str,
    amount_minor: int,
    note: str | None = None,
) -> ValueLinkResponse:
    """Link ``transaction`` to ``bill``: it saved or earned ``amount_minor``.

    One manual link per Expense: linking again replaces the earlier one (the
    Expense's own date decides the cycle). Derived value for this Expense and Bill is
    then dropped from the ledger, so nothing counts twice."""
    if kind not in ("saved", "earned"):
        raise ValueError("A value link is either saved or earned.")
    if int(amount_minor) <= 0:
        raise ValueError("A value link needs an amount above zero.")
    for old in await _live_value_links(db, user_id, transaction_id=transaction.id):
        await db.delete(old)
    link = FinanceValueLink(
        user_id=user_id,
        bill_id=bill.id,
        transaction_id=transaction.id,
        kind=kind,
        amount_minor=int(amount_minor),
        occurred_on=transaction.occurred_on,
        note=(note or "").strip()[:500] or None,
        derived=False,
    )
    db.add(link)
    await db.flush()
    _effect()
    return _value_link_response(link, bill.name)


async def clear_transaction_value_link(
    db: AsyncSession, user_id: str, transaction: FinanceTransaction
) -> bool:
    """Remove the Expense's manual link; true when there was one."""
    links = await _live_value_links(db, user_id, transaction_id=transaction.id)
    for link in links:
        await db.delete(link)
    await db.flush()
    if links:
        _effect()
    return bool(links)


async def bill_value_for(
    db: AsyncSession,
    user_id: str,
    bill: FinanceBill,
    *,
    occurrence: date,
    through: date,
    payments: list[FinanceTransaction],
) -> BillValue | None:
    """The Bill's value ledger for the cycle ending at ``occurrence``, computed on
    every read (see ``bill_value``). ``None`` while it has neither paid nor given
    anything back."""
    cycle_start = windows.bill_cycle_start(bill.recurrence, occurrence)
    manual = [
        bill_value.Entry(
            link.kind,  # type: ignore[arg-type]
            link.amount_minor,
            link.occurred_on,
            link.transaction_id,
        )
        for link in await _live_value_links(db, user_id, bill_id=bill.id)
    ]
    rule = bill_value.clean_benefit_rule(bill.benefit_rule) if bill.benefit_rule else None
    rule_rows: list[bill_value.RuleRow] = []
    if rule is not None and cycle_start < through:
        rows = await db.execute(
            select(FinanceTransaction).where(
                *_transaction_conditions(
                    user_id,
                    date_from=cycle_start + timedelta(days=1),
                    date_to=through,
                    direction=("expense", "refund"),
                    status="posted",
                ),
                FinanceTransaction.cashback.is_(False),
            )
        )
        rule_rows = [
            bill_value.RuleRow(
                row.id,
                row.occurred_on,
                row.my_share_minor,
                1 if row.direction == "expense" else -1,
            )
            for row in rows.scalars().all()
            if payee_key_of(row.counterparty, row.merchant) == rule["payee_match_key"]
        ]
    credits: list[bill_value.CashbackRow] = []
    if bill.recurrence == "yearly" and bill.account_id and cycle_start < through:
        rows = await db.execute(
            select(FinanceTransaction).where(
                *_transaction_conditions(
                    user_id,
                    date_from=cycle_start + timedelta(days=1),
                    date_to=through,
                    account_id=bill.account_id,
                    direction="refund",
                    status="posted",
                ),
                FinanceTransaction.cashback.is_(True),
            )
        )
        credits = [
            bill_value.CashbackRow(row.id, row.occurred_on, row.my_share_minor)
            for row in rows.scalars().all()
        ]
    extra_earned: list[bill_value.Entry] = []
    extra_paid: list[int] = []
    if bill.recurrence == "yearly" and bill.account_id and cycle_start < through:
        # Card statements (#528): only what no captured Expense already is. A line an
        # alert booked (captured_transaction_id set) is already a flagged credit above
        # or a payment attached to the Bill, so it is skipped here.
        from app.domains.finance.capture import card_statements

        for facts in await card_statements.card_facts(db, user_id, bill.account_id):
            for line in facts.lines:
                day = line.on or facts.period_end
                if line.captured_transaction_id or day is None:
                    continue
                if not cycle_start < day <= through:
                    continue
                if line.kind == "cashback":
                    extra_earned.append(
                        bill_value.Entry("earned", line.amount_minor, day, None, True)
                    )
                else:
                    extra_paid.append(line.amount_minor)
    ledger = bill_value.bill_value_ledger(
        cycle_start=cycle_start,
        through=through,
        payments=[payment.my_share_minor for payment in payments],
        manual=manual,
        rule=rule,
        rule_rows=rule_rows,
        cashback=credits,
        extra_earned=extra_earned,
        extra_paid=extra_paid,
    )
    if not (ledger.paid_minor or ledger.got_back_minor):
        return None
    return BillValue(
        paid_minor=ledger.paid_minor,
        saved_minor=ledger.saved_minor,
        earned_minor=ledger.earned_minor,
        got_back_minor=ledger.got_back_minor,
        net_minor=ledger.net_minor,
        last_used_on=ledger.last_used_on,
    )


async def bill_cycle_payments(
    db: AsyncSession,
    user_id: str,
    bill: FinanceBill,
    *,
    occurrence: date,
    through: date,
) -> list[FinanceTransaction]:
    """The Expenses that pay ``bill`` for the cycle ending at ``occurrence``.

    Derived on every call, never stored or linked: a posted, undeleted Expense
    (a refund, an unanswered ``needs_review`` row or another type never pays)
    whose payee key (counterparty, else merchant) equals the Bill's
    ``payee_match_key``, dated after the cycle start (one period before the
    occurrence, exclusive) and up to ``through``. Oldest first. A Bill with no key
    has no payments: nothing can attach.
    """
    if not bill.payee_match_key:
        return []
    start = windows.bill_cycle_start(bill.recurrence, occurrence)
    if through <= start:
        return []
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            *_spending_conditions(user_id, start + timedelta(days=1), through, direction="expense"),
            FinanceTransaction.status == "posted",
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    return [
        row
        for row in result.scalars().all()
        if payee_key_of(row.counterparty, row.merchant) == bill.payee_match_key
    ]


async def bill_cycle_payment(
    db: AsyncSession,
    user_id: str,
    bill: FinanceBill,
    *,
    occurrence: date,
    through: date,
) -> FinanceTransaction | None:
    """The latest payment attached to the cycle, or ``None`` while it is unpaid."""
    payments = await bill_cycle_payments(db, user_id, bill, occurrence=occurrence, through=through)
    return payments[-1] if payments else None


async def suggested_bills(
    db: AsyncSession, user_id: str, *, as_of: date | None = None
) -> list[SuggestedBill]:
    """Payees the recurring detector (#524) finds that no Bill tracks yet.

    Monthly and yearly payees plus the likely-yearly single charges (a membership
    or annual fee seen once). Each carries what a one-tap create needs: a likely
    yearly or yearly payee becomes a ``yearly`` Bill, due one cycle after its last
    charge. A payee is "tracked" by any Bill with its key, paused ones included, and
    a payee the owner dismissed as "Not a bill" (#533) is never suggested again.
    """
    day = as_of or await today(db, user_id)
    tracked = {
        bill.payee_match_key
        for bill in await list_bills(db, user_id, include_inactive=True)
        if bill.payee_match_key
    }
    dismissed = set(
        (
            await db.execute(
                select(FinanceDismissedSuggestion.payee_match_key).where(
                    FinanceDismissedSuggestion.user_id == user_id
                )
            )
        )
        .scalars()
        .all()
    )
    tracked |= dismissed
    suggestions = [
        SuggestedBill(
            payee_match_key=payee.match_key,
            name=payee.label,
            cadence=payee.cadence,
            recurrence="monthly" if payee.cadence == "monthly" else "yearly",
            amount_minor=payee.typical_minor,
            due_on=payee.next_expected_on,
            last_charged_on=payee.last_charged_on,
            head_id=payee.head_id,
        )
        for payee in await recurring_payees(db, user_id, as_of=day)
        if payee.match_key not in tracked
    ]
    return await _with_card_fee_suggestions(db, user_id, suggestions, dismissed)


async def dismiss_suggested_bill(db: AsyncSession, user_id: str, payee_key: str) -> None:
    """Turn a Suggested Bill down for good ("Not a bill", #533); repeating it is a no-op."""
    exists_already = await db.scalar(
        select(FinanceDismissedSuggestion.id).where(
            FinanceDismissedSuggestion.user_id == user_id,
            FinanceDismissedSuggestion.payee_match_key == payee_key,
        )
    )
    if exists_already is None:
        db.add(FinanceDismissedSuggestion(user_id=user_id, payee_match_key=payee_key))
        await db.flush()


async def undismiss_suggested_bill(db: AsyncSession, user_id: str, payee_key: str) -> None:
    """Undo a dismissal so the detector may suggest the payee again."""
    await db.execute(
        sql_delete(FinanceDismissedSuggestion).where(
            FinanceDismissedSuggestion.user_id == user_id,
            FinanceDismissedSuggestion.payee_match_key == payee_key,
        )
    )


async def _with_card_fee_suggestions(
    db: AsyncSession, user_id: str, suggestions: list[SuggestedBill], dismissed: set[str]
) -> list[SuggestedBill]:
    """Add each card's annual-fee Bill that its statement revealed (#528).

    The fee is read from the card's statement, so it is a yearly Bill on that card,
    due one cycle after the fee was charged. A card with any yearly Bill is tracked.
    """
    # Local import: the capture package imports this module.
    from app.domains.finance.capture import card_statements

    taken = {suggestion.payee_match_key for suggestion in suggestions} | dismissed
    for fee in await card_statements.fee_suggestions(db, user_id):
        name = f"{fee.account_name} annual fee"
        key = payee_match_key(name) or name.lower()
        if key in taken:
            continue
        taken.add(key)
        try:
            due = fee.charged_on.replace(year=fee.charged_on.year + 1)
        except ValueError:  # a 29 Feb charge: the next cycle falls on 1 March
            due = fee.charged_on.replace(year=fee.charged_on.year + 1, month=3, day=1)
        suggestions.append(
            SuggestedBill(
                payee_match_key=key,
                name=name,
                cadence="yearly",
                recurrence="yearly",
                amount_minor=fee.amount_minor,
                due_on=due,
                last_charged_on=fee.charged_on,
                account_id=fee.account_id,
            )
        )
    return suggestions


async def get_bill(db: AsyncSession, user_id: str, bill_id: str) -> FinanceBill | None:
    result = await db.execute(
        select(FinanceBill).where(FinanceBill.user_id == user_id, FinanceBill.id == bill_id)
    )
    return result.scalar_one_or_none()


async def _validate_bill_links(
    db: AsyncSession, user_id: str, data: dict
) -> tuple[str | None, str | None]:
    head_id = data.get("head_id")
    if head_id and await get_head(db, user_id, head_id) is None:
        raise ValueError(f"Head '{head_id}' was not found.")
    account_id = data.get("account_id")
    if account_id and await get_account(db, user_id, account_id) is None:
        raise ValueError(f"Account '{account_id}' was not found.")
    return head_id, account_id


def _bill_payee_key(value: str | None) -> str | None:
    """A Bill's payee key, stored as given (trimmed, lower-cased); blank clears it.

    The key is *already* a ``payee_match_key`` (the detector's, the Assistant turns
    words into one with ``payee_key_of``): re-normalising a stored key is not
    idempotent for a VPA-shaped one, which would silently stop it matching. A key
    too short to identify anything is refused rather than attaching unrelated
    payments."""
    key = " ".join((value or "").lower().split())
    if not key:
        return None
    if len(key) < 3:
        raise ValueError(f"'{value}' is too generic a payee to attach payments by.")
    return key


async def create_bill(db: AsyncSession, user_id: str, data: dict) -> FinanceBill:
    if int(data["amount_minor"]) < 0:
        raise ValueError("A Bill amount cannot be negative.")
    head_id, account_id = await _validate_bill_links(db, user_id, data)
    bill = FinanceBill(
        payee_match_key=_bill_payee_key(data.get("payee_match_key")),
        benefit_rule=bill_value.clean_benefit_rule(data.get("benefit_rule")),
        user_id=user_id,
        name=_clean_name(data["name"]),
        amount_minor=int(data["amount_minor"]),
        due_on=data["due_on"],
        recurrence=data.get("recurrence") or "none",
        is_active=bool(data.get("is_active", True)),
        head_id=head_id,
        account_id=account_id,
        currency=data.get("currency") or "INR",
        renewal_prompt=data.get("renewal_prompt") or "on",
    )
    db.add(bill)
    await db.flush()
    _effect()
    return bill


_BILL_NON_NULLABLE = (
    "name",
    "amount_minor",
    "due_on",
    "recurrence",
    "is_active",
    "renewal_prompt",
)


async def update_bill(db: AsyncSession, user_id: str, bill: FinanceBill, data: dict) -> FinanceBill:
    for field in _BILL_NON_NULLABLE:
        if field in data and data[field] is None:
            raise ValueError(f"A Bill's {field.replace('_', ' ')} cannot be blank.")
    if data.get("amount_minor") is not None and int(data["amount_minor"]) < 0:
        raise ValueError("A Bill amount cannot be negative.")
    if "head_id" in data or "account_id" in data:
        await _validate_bill_links(db, user_id, data)
    for field in (
        "name",
        "amount_minor",
        "due_on",
        "recurrence",
        "is_active",
        "head_id",
        "account_id",
        "payee_match_key",
        "benefit_rule",
        "renewal_prompt",
    ):
        if field not in data:
            continue
        value = data[field]
        if field == "name":
            value = _clean_name(value)
            if not value:
                raise ValueError("A Bill needs a name.")
        elif field == "payee_match_key":
            value = _bill_payee_key(value)
        elif field == "benefit_rule":
            value = bill_value.clean_benefit_rule(value)
        setattr(bill, field, value)
    await db.flush()
    await db.refresh(bill)
    if not bill.is_active or bill.renewal_prompt != "on":
        # A stopped Bill, or one the owner asked never to be asked about, has
        # nothing left to ask: its pending renewal prompt leaves the bell (#521).
        from app.domains.finance import renewal

        await renewal.resolve_pending_for_bill(db, user_id, bill.id)
    _effect()
    return bill


async def delete_bill(db: AsyncSession, bill: FinanceBill) -> None:
    # Its manual value links go with it: they have no meaning without the Bill.
    await db.execute(sql_delete(FinanceValueLink).where(FinanceValueLink.bill_id == bill.id))
    from app.domains.finance import renewal

    await renewal.resolve_pending_for_bill(db, bill.user_id, bill.id)
    await db.delete(bill)
    await db.flush()
    _effect()


# --- Transactions -------------------------------------------------------------


def _net_spend(direction: str, my_share_minor: int) -> int:
    """Signed contribution to spending: Expenses add, refunds subtract."""
    if direction == "expense":
        return my_share_minor
    if direction == "refund":
        return -my_share_minor
    return 0


def _validate_transaction_amounts(
    amount_minor: int, my_share_minor: int | None, direction: str
) -> int:
    if amount_minor < 0:
        raise ValueError("An amount cannot be negative.")
    share = amount_minor if my_share_minor is None else int(my_share_minor)
    if share < 0 or share > amount_minor:
        raise ValueError("My share must be between zero and the total paid.")
    if direction not in _SPENDING_DIRECTIONS:
        # Income, transfers and investments are recorded for the month's cash
        # flow, but they are never split: My share is the whole amount.
        share = amount_minor
    return share


def _tag_condition(tag: str) -> ColumnElement[bool]:
    """``tag`` is one of the row's tags (exact, after normalisation)."""
    each = func.json_each(FinanceTransaction.tags).table_valued("value")
    return exists(select(literal_column("1")).select_from(each).where(each.c.value == tag))


def _head_attributed() -> ColumnElement[bool]:
    """Rows that count toward a Head: a cashback credit (#527) is card value, so it
    lowers total Spent but is attributed to no Head, whatever ``head_id`` it carries."""
    return FinanceTransaction.cashback.is_(False)


def _transaction_conditions(
    user_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    head_id: str | None = None,
    account_id: str | None = None,
    one_off: bool | None = None,
    direction: str | Sequence[str] | None = None,
    status: str | None = None,
    task_id: str | None = None,
    query: str | None = None,
    tag: str | None = None,
) -> list[ColumnElement[bool]]:
    """The list filter. ``head_id="none"`` selects rows with no Head (the "Not
    sorted yet" bar); any Head filter leaves cashback out, since it belongs to no
    Head; ``direction`` is one type or several (``expense,refund``)."""
    conditions: list[ColumnElement[bool]] = [
        FinanceTransaction.user_id == user_id,
        FinanceTransaction.deleted_at.is_(None),
    ]
    if date_from is not None:
        conditions.append(FinanceTransaction.occurred_on >= date_from)
    if date_to is not None:
        conditions.append(FinanceTransaction.occurred_on <= date_to)
    if head_id == NO_HEAD:
        conditions.append(FinanceTransaction.head_id.is_(None))
    elif head_id is not None:
        conditions.append(FinanceTransaction.head_id == head_id)
    if head_id is not None:
        conditions.append(_head_attributed())  # cashback belongs to no Head (#527)
    if account_id is not None:
        conditions.append(FinanceTransaction.account_id == account_id)
    if one_off is not None:
        conditions.append(FinanceTransaction.one_off.is_(one_off))
    if isinstance(direction, str):
        conditions.append(FinanceTransaction.direction == direction)
    elif direction is not None:
        conditions.append(FinanceTransaction.direction.in_(list(direction)))
    if status is not None:
        conditions.append(FinanceTransaction.status == status)
    if task_id is not None:
        conditions.append(FinanceTransaction.task_id == task_id)
    if tag is not None:
        normalized = normalize_tag(tag)
        # A tag that normalises to nothing can match no row.
        conditions.append(
            _tag_condition(normalized) if normalized else FinanceTransaction.id.is_(None)
        )
    if query:
        # The owner's text is literal: % and _ are not wildcards.
        literal = (
            query.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        needle = f"%{literal}%"
        conditions.append(
            or_(
                *(
                    func.lower(func.coalesce(column, "")).like(needle, escape="\\")
                    for column in (
                        FinanceTransaction.title,
                        FinanceTransaction.merchant,
                        FinanceTransaction.counterparty,
                        FinanceTransaction.note,
                    )
                )
            )
        )
    return conditions


def _spend_expression() -> ColumnElement[int]:
    """Signed spending contribution: Expenses add My share, refunds subtract."""
    return case(
        (FinanceTransaction.direction == "expense", FinanceTransaction.my_share_minor),
        (FinanceTransaction.direction == "refund", -FinanceTransaction.my_share_minor),
        else_=0,
    )


async def list_transactions(
    db: AsyncSession,
    user_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    head_id: str | None = None,
    account_id: str | None = None,
    one_off: bool | None = None,
    direction: str | Sequence[str] | None = None,
    status: str | None = None,
    task_id: str | None = None,
    query: str | None = None,
    tag: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[FinanceTransaction]:
    conditions = _transaction_conditions(
        user_id,
        date_from=date_from,
        date_to=date_to,
        head_id=head_id,
        account_id=account_id,
        one_off=one_off,
        direction=direction,
        status=status,
        task_id=task_id,
        query=query,
        tag=tag,
    )
    statement = (
        select(FinanceTransaction)
        .where(*conditions)
        .order_by(
            FinanceTransaction.occurred_on.desc(),
            FinanceTransaction.created_at.desc(),
            # ``created_at`` is a second-resolution server stamp, so rows booked
            # in one second (a backfill, a batch) used to tie and fall back to a
            # random uuid order. SQLite's rowid is insertion order: newest first.
            literal_column("finance_transactions.rowid").desc(),
        )
        .limit(min(max(limit, 0), 500))
        .offset(max(offset, 0))
    )
    result = await db.execute(statement)
    return list(result.scalars().all())


async def transaction_summary(db: AsyncSession, user_id: str, **filters) -> tuple[int, int]:
    """``(matching rows, net spend)`` over the **whole filter**, not one page.

    The count covers every matching row; the net spend leaves out unanswered
    (``needs_review``) rows exactly as Spent, by-Head and trends do, unless the
    filter asks for them, so the list total, the month and chat agree.
    """
    filters.pop("limit", None)
    filters.pop("offset", None)
    conditions = _transaction_conditions(user_id, **filters)
    count = await db.scalar(select(func.count()).select_from(FinanceTransaction).where(*conditions))
    spend_conditions = list(conditions)
    if filters.get("status") != "needs_review":
        spend_conditions.append(FinanceTransaction.status != "needs_review")
    total = await db.scalar(
        select(func.coalesce(func.sum(_spend_expression()), 0)).where(*spend_conditions)
    )
    return int(count or 0), int(total or 0)


async def get_transaction(
    db: AsyncSession, user_id: str, transaction_id: str, *, include_deleted: bool = False
) -> FinanceTransaction | None:
    statement = select(FinanceTransaction).where(
        FinanceTransaction.user_id == user_id,
        FinanceTransaction.id == transaction_id,
    )
    if not include_deleted:
        statement = statement.where(FinanceTransaction.deleted_at.is_(None))
    result = await db.execute(statement)
    return result.scalar_one_or_none()


async def _transaction_names(
    db: AsyncSession, user_id: str, transactions: list[FinanceTransaction]
) -> tuple[dict[str, str], dict[str, str]]:
    head_ids = {row.head_id for row in transactions if row.head_id}
    account_ids = {row.account_id for row in transactions if row.account_id}
    heads: dict[str, str] = {}
    accounts: dict[str, str] = {}
    if head_ids:
        result = await db.execute(
            select(FinanceHead.id, FinanceHead.name).where(
                FinanceHead.user_id == user_id, FinanceHead.id.in_(head_ids)
            )
        )
        heads = {row[0]: row[1] for row in result.all()}
    if account_ids:
        result = await db.execute(
            select(FinanceAccount.id, FinanceAccount.name).where(
                FinanceAccount.user_id == user_id, FinanceAccount.id.in_(account_ids)
            )
        )
        accounts = {row[0]: row[1] for row in result.all()}
    return heads, accounts


async def _evidence_record_ids(
    db: AsyncSession, user_id: str, transactions: list[FinanceTransaction]
) -> dict[str, set[str]]:
    """Source-record ids behind each transaction, owner-scoped.

    A record is behind a row when a capture candidate booked or merged into it
    (``candidate.transaction_id``), or when it is the message the row's
    ``external_ref`` names on the same source. Both links are unioned, so a row
    that was booked from one message and merged a second counts two.
    """
    by_transaction: dict[str, set[str]] = {row.id: set() for row in transactions}
    if not transactions:
        return by_transaction
    candidates = await db.execute(
        select(FinanceCaptureCandidate.transaction_id, FinanceCaptureCandidate.source_record_id)
        .join(
            FinanceSourceRecord,
            FinanceSourceRecord.id == FinanceCaptureCandidate.source_record_id,
        )
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceSourceRecord.user_id == user_id,
            FinanceCaptureCandidate.transaction_id.in_(list(by_transaction)),
        )
    )
    for transaction_id, record_id in candidates.all():
        by_transaction[transaction_id].add(record_id)
    refs = {(row.source, row.external_ref): row.id for row in transactions if row.external_ref}
    if refs:
        records = await db.execute(
            select(
                FinanceSourceRecord.id,
                FinanceSourceRecord.source,
                FinanceSourceRecord.external_message_id,
            ).where(
                FinanceSourceRecord.user_id == user_id,
                tuple_(FinanceSourceRecord.source, FinanceSourceRecord.external_message_id).in_(
                    list(refs)
                ),
            )
        )
        for record_id, source, message_id in records.all():
            by_transaction[refs[(source, message_id)]].add(record_id)
    return by_transaction


async def serialize_transactions(
    db: AsyncSession, user_id: str, transactions: list[FinanceTransaction]
) -> list[TransactionResponse]:
    heads, accounts = await _transaction_names(db, user_id, transactions)
    evidence = await _evidence_record_ids(db, user_id, transactions)
    remembered = await money_values.remembered_for(
        db, user_id, [row.id for row in transactions if row.note]
    )
    return [
        serialize_transaction(
            row,
            head_name=heads.get(row.head_id) if row.head_id else None,
            account_name=accounts.get(row.account_id) if row.account_id else None,
            evidence_count=len(evidence.get(row.id, ())),
            remembered=(
                RememberedValue(id=remembered[row.id][0], text=remembered[row.id][1])
                if row.id in remembered
                else None
            ),
        )
        for row in transactions
    ]


# The extraction kind the email pipeline stores (#354) → the drawer's label.
_EVIDENCE_KINDS = {
    "bank_alert": "bank_alert",
    "upi_alert": "bank_alert",
    "card_alert": "card_alert",
    "merchant_receipt": "merchant_receipt",
    "investment_confirmation": "investment",
    "statement": "statement",
}


def _evidence_kind(record_kind: str | None, account_kind: str | None) -> str:
    """The evidence kind the drawer labels, from what capture recorded.

    The email pipeline stores the extraction kind on the source record; a
    record without one (older evidence) falls back to its candidate's account:
    a bank or card alert, else ``other``.
    """
    if record_kind:
        return _EVIDENCE_KINDS.get(record_kind, "other")
    if account_kind == "bank":
        return "bank_alert"
    if account_kind == "credit_card":
        return "card_alert"
    if account_kind == "investment":
        return "investment"
    return "other"  # wallet, loan and unknown kinds


async def transaction_evidence(
    db: AsyncSession, user_id: str, transaction: FinanceTransaction
) -> list[EvidenceResponse]:
    """The source records behind one row: headers only, never the raw body."""
    ids = (await _evidence_record_ids(db, user_id, [transaction]))[transaction.id]
    if not ids:
        return []
    records = await db.execute(
        select(FinanceSourceRecord)
        .where(FinanceSourceRecord.user_id == user_id, FinanceSourceRecord.id.in_(ids))
        .order_by(FinanceSourceRecord.received_at, FinanceSourceRecord.created_at)
    )
    candidate_rows = await db.execute(
        select(FinanceCaptureCandidate.source_record_id, FinanceAccount.kind)
        .outerjoin(
            FinanceAccount,
            (FinanceAccount.id == FinanceCaptureCandidate.account_id)
            & (FinanceAccount.user_id == user_id),
        )
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.source_record_id.in_(ids),
        )
    )
    account_kinds = dict(candidate_rows.all())
    connected_email = (
        await db.execute(
            select(FinanceGmailConnection.email).where(FinanceGmailConnection.user_id == user_id)
        )
    ).scalar_one_or_none()
    return [
        EvidenceResponse(
            id=record.id,
            source=record.source,
            kind=_evidence_kind(record.kind, account_kinds.get(record.id)),  # type: ignore[arg-type]
            sender=record.sender,
            subject=record.subject,
            received_at=record.received_at,
            summary=record.summary or record.parse_note,
            url=gmail_message_url(record.source, connected_email, record.external_message_id),
        )
        for record in records.scalars().all()
    ]


async def transaction_list_response(
    db: AsyncSession, user_id: str, **filters
) -> TransactionListResponse:
    """One page of rows plus the count/total across the entire filter."""
    rows = await list_transactions(db, user_id, **filters)
    total_count, total = await transaction_summary(db, user_id, **filters)
    serialized = await serialize_transactions(db, user_id, rows)
    return TransactionListResponse(
        transactions=serialized,
        count=len(rows),
        total_count=total_count,
        total_minor=total,
    )


async def _validate_transaction_links(
    db: AsyncSession, user_id: str, data: dict
) -> tuple[FinanceHead | None, str | None, str | None]:
    """Validate every reference before creating a Head (no partial writes)."""
    account_id = data.get("account_id")
    if account_id and await get_account(db, user_id, account_id) is None:
        raise ValueError(f"Account '{account_id}' was not found.")
    await _validate_counter_account(db, user_id, data.get("counter_account_id"), account_id)
    task_id = data.get("task_id")
    if task_id and await get_owned_task(db, user_id, task_id) is None:
        raise ValueError(f"Task '{task_id}' was not found.")
    head = await resolve_head(
        db,
        user_id,
        head_id=data.get("head_id"),
        name=data.get("head"),
        create=True,
    )
    return head, account_id, task_id


async def _validate_counter_account(
    db: AsyncSession, user_id: str, counter_account_id: str | None, account_id: str | None
) -> None:
    if not counter_account_id:
        return
    if await get_account(db, user_id, counter_account_id) is None:
        raise ValueError(f"Account '{counter_account_id}' was not found.")
    if counter_account_id == account_id:
        raise ValueError("A transfer's other account must differ from its account.")


# What a one-tap answer may change: the row's classification, never its money,
# date, account, source identity, task link or review state.
REVIEW_PATCH_FIELDS = frozenset(
    {
        "direction",
        "head_id",
        "head",
        "title",
        "tags",
        "counterparty",
        "counter_account_id",
        "place",
        "one_off",
        "account_answer",
        # "Which account paid ₹X to Y?" (#354): one of the owner's own accounts.
        "account_id",
        "duplicate_answer",
        # Which way family money went; only beside ``direction: family``.
        "flow",
    }
)

# A payment to or from a person is spending/income, family, or the owner's own
# money moving. Question text is the capture's; these are its one-tap answers,
# leading with the type the row already has so a tap on it only posts the row.
_PERSON_ANSWERS = {
    "debit": (
        {"label": "Spending", "patch": {"direction": "expense"}},
        {"label": "Family", "patch": {"direction": FAMILY}},
        {"label": "Moved to my account", "patch": {"direction": "transfer"}},
    ),
    "credit": (
        {"label": "Came in", "patch": {"direction": "income"}},
        {"label": "Family", "patch": {"direction": FAMILY}},
        {"label": "Moved from my account", "patch": {"direction": "transfer"}},
    ),
    # No proven side: the answer has to say which way the money went.
    None: (
        {"label": "Family — sent", "patch": {"direction": FAMILY, "flow": "out"}},
        {"label": "Family — received", "patch": {"direction": FAMILY, "flow": "in"}},
        {"label": "Spending", "patch": {"direction": "expense"}},
    ),
}


def person_payee_review_options(side: str | None, current: str | None = None) -> list[dict]:
    """The one-tap answers for "spending, family or money moved?" about a person.

    ``side`` is the proven flow (``debit``/``credit``). With no proven side the
    answers are "Family — sent" / "Family — received" (each sets ``flow``) and
    Spending. ``current`` (the row's booked type) is moved first when it is one
    of the answers. Every patch is reclassify-only and passes
    ``REVIEW_PATCH_FIELDS``; on a proven side ``family`` keeps the row's side.
    """
    answers = [
        {"label": option["label"], "patch": dict(option["patch"])}
        for option in _PERSON_ANSWERS[side if side in ("debit", "credit") else None]
    ]
    answers.sort(key=lambda option: option["patch"]["direction"] != current)
    return answers


# --- The per-account question (#354) --------------------------------------------
#
# Capture confirms an account itself when the bank's own alert says the digits are
# the owner's ("debited from your A/c XX9556"). Only digits that could be someone
# else's ask one question for the account, not one per row: "Is HDFC Bank ••2210
# yours?". Every such row carries the same text. "Yes, mine" (or confirming the
# account in settings) confirms it and posts every row that waited only for it.
# An account that is not the owner's is archived from Money settings, which takes
# its captured rows out of the totals (undoable). Answering a row staged for
# another reason never confirms the account.
ACCOUNT_ANSWERS = ("mine",)


def account_review_question(account: FinanceAccount) -> str:
    who = account.institution or account.name
    if account.kind == "wallet":  # "Is ICICI FASTag ••5569 yours?" (stable across renames)
        who = fastag.wallet_name(account.institution) if account.institution else account.name
    return f"Is {who} ••{account.last4} yours?" if account.last4 else f"Is {who} yours?"


def account_review_options() -> list[dict]:
    return [{"label": "Yes, mine", "patch": {"account_answer": "mine"}}]


async def rows_waiting_on_account(
    db: AsyncSession, user_id: str, account: FinanceAccount
) -> list[FinanceTransaction]:
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.account_id == account.id,
            FinanceTransaction.status == "needs_review",
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.review_question == account_review_question(account),
        )
    )
    return list(result.scalars().all())


async def _staged_candidate_of(
    db: AsyncSession, user_id: str, transaction_id: str
) -> FinanceCaptureCandidate | None:
    result = await db.execute(
        select(FinanceCaptureCandidate)
        .where(
            FinanceCaptureCandidate.user_id == user_id,
            FinanceCaptureCandidate.transaction_id == transaction_id,
            FinanceCaptureCandidate.status == "staged",
        )
        .order_by(FinanceCaptureCandidate.created_at)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _sync_candidates(
    db: AsyncSession,
    user_id: str,
    row: FinanceTransaction,
    *,
    before_status: str,
    owner_edit: bool,
) -> None:
    """A capture candidate follows its row's waiting state.

    Posting a waiting row answers its question, so every candidate still
    ``staged`` on it closes: ``approved`` for the owner's answer, ``auto_posted``
    for an automated post (as the requeue does). Without this an answered row
    stays a review item. Putting a posted row back to waiting (an undo) reopens
    the candidate that closed, unless the caller already staged one.
    """
    from app.domains.finance.capture import pipeline  # lazy: capture builds on this

    if before_status == "needs_review" and row.status == "posted":
        result = await db.execute(
            select(FinanceCaptureCandidate).where(
                FinanceCaptureCandidate.user_id == user_id,
                FinanceCaptureCandidate.transaction_id == row.id,
                FinanceCaptureCandidate.status == pipeline.STAGED,
            )
        )
        for candidate in result.scalars().all():
            candidate.status = pipeline.CHOSEN if owner_edit else pipeline.AUTO_POSTED
            candidate.reviewed_at = _utcnow()
    elif before_status == "posted" and row.status == "needs_review":
        if await _staged_candidate_of(db, user_id, row.id) is not None:
            return
        result = await db.execute(
            select(FinanceCaptureCandidate)
            .where(
                FinanceCaptureCandidate.user_id == user_id,
                FinanceCaptureCandidate.transaction_id == row.id,
                FinanceCaptureCandidate.status.in_((pipeline.CHOSEN, pipeline.AUTO_POSTED)),
            )
            .order_by(
                FinanceCaptureCandidate.reviewed_at.desc().nulls_last(),
                FinanceCaptureCandidate.created_at.desc(),
            )
            .limit(1)
        )
        closed = result.scalar_one_or_none()
        if closed is not None:
            closed.status = pipeline.STAGED
            closed.reviewed_at = None


async def _confirm_account(db: AsyncSession, user_id: str, account: FinanceAccount) -> None:
    """The owner owns this account: confirm it and post rows that waited only for it.

    A row that also waits on something else (a possible repeat, its type) now
    asks that question instead; nothing posts past an open question.
    """
    # Lazy: the capture package builds on this service.
    from app.domains.finance.capture import own_money

    for row in await rows_waiting_on_account(db, user_id, account):
        candidate = await _staged_candidate_of(db, user_id, row.id)
        remaining = [
            reason
            for reason in (candidate.review_reasons or [] if candidate is not None else [])
            if reason != "new_account"
        ]
        if not remaining:
            row.status = "posted"
            if candidate is not None:
                candidate.review_reasons = []
            await _sync_candidates(db, user_id, row, before_status="needs_review", owner_edit=False)
            continue
        question, options = own_money.question_for(
            remaining[0],
            side="credit" if row.direction in ("income", "refund") else "debit",
            amount_minor=row.amount_minor,
            payee=row.merchant or row.counterparty,
            booking_type=row.direction,
            day=row.occurred_on,
            account=account,
        )
        if remaining[0] == "possible_duplicate":
            from app.domains.finance.capture import pipeline  # lazy: capture builds on this

            question = await pipeline.row_duplicate_question(db, user_id, question, row)
        row.review_question = question
        row.review_options = await _review_options(db, user_id, options)
        candidate.review_reasons = remaining
    account.discovered = False
    await db.flush()
    await own_money.reclassify_for_account(db, user_id, account)


async def _archive_rows(db: AsyncSession, user_id: str, account: FinanceAccount) -> None:
    """Archiving takes the account's captured rows out of every total; restoring
    brings exactly those back.

    Archived: every waiting row on it, and every captured row the owner never
    edited, leaves the ledger (soft, stamped with the archive moment); a manual or
    owner-edited row is the owner's own record and stays. The account is never
    re-discovered while archived. Restored: the rows stamped with that moment
    return.
    """
    if account.is_archived:
        now = _utcnow()
        result = await db.execute(
            select(FinanceTransaction).where(
                FinanceTransaction.user_id == user_id,
                FinanceTransaction.account_id == account.id,
                FinanceTransaction.deleted_at.is_(None),
                or_(
                    FinanceTransaction.status == "needs_review",
                    and_(
                        FinanceTransaction.source != "manual",
                        FinanceTransaction.user_edited.is_(False),
                    ),
                ),
            )
        )
        for row in result.scalars().all():
            row.deleted_at = now
        account.archived_at = now
    else:
        if account.archived_at is not None:
            result = await db.execute(
                select(FinanceTransaction).where(
                    FinanceTransaction.user_id == user_id,
                    FinanceTransaction.account_id == account.id,
                    FinanceTransaction.deleted_at == account.archived_at,
                )
            )
            for row in result.scalars().all():
                row.deleted_at = None
        account.archived_at = None
    await db.flush()
    await retrip_owner(db, user_id)


async def _review_options(db: AsyncSession, user_id: str, options: list | None) -> list[dict]:
    """Stored review options: ≤ 3, each patch reduced to the keys it sets.

    A patch may only carry ``REVIEW_PATCH_FIELDS``, is validated as a
    ``TransactionUpdate``, and every reference must already exist and be the
    owner's: a Head named by ``head`` is resolved, never created, so tapping an
    answer can never invent a Head.
    """
    stored: list[dict] = []
    for option in options or []:
        parsed = option if isinstance(option, ReviewOption) else ReviewOption.model_validate(option)
        disallowed = sorted(set(parsed.patch) - REVIEW_PATCH_FIELDS)
        if disallowed:
            raise ValueError(f"A review answer cannot set {', '.join(disallowed)}.")
        if "flow" in parsed.patch and parsed.patch.get("direction") != FAMILY:
            raise ValueError("Only a family answer can say which way the money went.")
        patch = TransactionUpdate.model_validate(parsed.patch).model_dump(
            mode="json", exclude_unset=True
        )
        if patch.get("head_id") and await get_head(db, user_id, patch["head_id"]) is None:
            raise ValueError(f"Head '{patch['head_id']}' was not found.")
        if patch.get("head") and await _find_head_by_name(db, user_id, patch["head"]) is None:
            raise ValueError(f"Head '{patch['head']}' was not found.")
        for key in ("counter_account_id", "account_id"):
            linked = patch.get(key)
            if linked and await get_account(db, user_id, linked) is None:
                raise ValueError(f"Account '{linked}' was not found.")
        stored.append({"label": parsed.label.strip(), "patch": patch})
    if len(stored) > 3:
        raise ValueError("A review question offers at most three answers.")
    return stored


def _clean_optional(value: str | None) -> str | None:
    return _clean_name(value) or None


async def _check_external_ref(
    db: AsyncSession,
    user_id: str,
    source: str,
    external_ref: str | None,
    *,
    exclude_id: str | None = None,
) -> None:
    if not external_ref:
        return
    statement = select(FinanceTransaction.id).where(
        FinanceTransaction.user_id == user_id,
        FinanceTransaction.source == source,
        FinanceTransaction.external_ref == external_ref,
    )
    if exclude_id is not None:
        statement = statement.where(FinanceTransaction.id != exclude_id)
    if (await db.execute(statement)).scalar_one_or_none() is not None:
        raise ValueError("That source message is already recorded.")


async def create_transaction(db: AsyncSession, user_id: str, data: dict) -> FinanceTransaction:
    day = data.get("occurred_on") or await today(db, user_id)
    direction = data.get("direction") or "expense"
    amount_minor = int(data["amount_minor"])
    my_share_minor = _validate_transaction_amounts(
        amount_minor, data.get("my_share_minor"), direction
    )
    source = data.get("source") or "manual"
    # Validate every input before the first write: a duplicate external_ref must
    # not leave a newly created Head behind, and the ledger must own the
    # default Heads from the first Expense that ever reaches it.
    await _check_external_ref(db, user_id, source, data.get("external_ref"))
    await ensure_default_heads(db, user_id)
    review_options = await _review_options(db, user_id, data.get("review_options"))
    head, account_id, task_id = await _validate_transaction_links(db, user_id, data)
    flow = None
    if direction == FAMILY:
        flow = data.get("flow") or "out"
        if flow not in FAMILY_FLOWS:
            raise ValueError("A family row's flow is out (sent) or in (received).")
    cashback = bool(data.get("cashback", False))
    if cashback and direction != "refund":
        raise ValueError("Only a refund can be cashback.")
    transaction = FinanceTransaction(
        user_id=user_id,
        occurred_on=day,
        amount_minor=amount_minor,
        my_share_minor=my_share_minor,
        currency=data.get("currency") or "INR",
        direction=direction,
        flow=flow,
        one_off=bool(data.get("one_off", False)),
        cashback=cashback,
        head_id=head.id if head is not None else None,
        account_id=account_id,
        merchant=_clean_name(data.get("merchant")) or None,
        note=_clean_name(data.get("note")) or None,
        task_id=task_id,
        source=source,
        status=data.get("status") or "posted",
        external_ref=data.get("external_ref"),
        title=_clean_optional(data.get("title")),
        tags=normalize_tags(data.get("tags")),
        counterparty=_clean_optional(data.get("counterparty")),
        counter_account_id=data.get("counter_account_id") or None,
        place=normalize_place(data.get("place")),
        review_question=_clean_optional(data.get("review_question")),
        review_options=review_options,
        user_edited=bool(data.get("user_edited", False)),
    )
    # A trip tag the caller wrote is theirs: the derived trip leaves the row alone.
    transaction.trip_opt_out = any(trips.is_trip_tag(tag) for tag in transaction.tags or [])
    db.add(transaction)
    await db.flush()
    if transaction.note and transaction.source == "manual":
        # Only the owner's own words: email-derived rows never feed memory.
        money_values.mark_note_changed(db, user_id, transaction.id)
    if transaction.place or trips.is_travel(transaction):
        await retrip_owner(db, user_id)
    if transaction.status == "needs_review":
        await _sync_bell(db, user_id)
    _effect()
    return transaction


# The fields whose *changed value* claims a row for the owner. Review state, a
# task link, a note or a place never does; nor does re-sending a current value
# (answering with the type the row already has).
_CLAIMING_FIELDS = (
    "title",
    "head_id",
    "tags",
    "direction",
    "flow",
    "amount_minor",
    "my_share_minor",
)


def _claim_snapshot(transaction: FinanceTransaction) -> tuple:
    return tuple(
        list(getattr(transaction, field) or []) if field == "tags" else getattr(transaction, field)
        for field in _CLAIMING_FIELDS
    )


async def _ask_next_reason(
    db: AsyncSession, user_id: str, transaction: FinanceTransaction, reason: str
) -> None:
    """Put the row's question and options on the reason it now waits on."""
    from app.domains.finance.capture import own_money  # lazy: capture builds on this

    question, options = own_money.question_for(
        reason,
        side="credit" if transaction.direction in ("income", "refund") else "debit",
        amount_minor=transaction.amount_minor,
        payee=transaction.merchant or transaction.counterparty,
        booking_type=transaction.direction,
        day=transaction.occurred_on,
        account=await get_account(db, user_id, transaction.account_id),
    )
    if reason == "possible_duplicate":
        from app.domains.finance.capture import pipeline  # lazy: capture builds on this

        question = await pipeline.row_duplicate_question(db, user_id, question, transaction)
    transaction.review_question = question
    transaction.review_options = await _review_options(db, user_id, options)


async def update_transaction(
    db: AsyncSession,
    user_id: str,
    transaction: FinanceTransaction,
    data: dict,
    *,
    owner_edit: bool = True,
    retrip: bool = True,
) -> FinanceTransaction:
    """Correct an Expense, preserving everything the caller did not mention.

    My share is only re-derived when the total or the share is actually in the
    payload: a head/merchant/date/flag-only correction must never silently reset
    a split back to the full amount. Every reference and the idempotency key are
    validated before the row (or a Head) is mutated, so a rejected update leaves
    no partial write behind.

    An owner edit (REST PATCH, ``finance.update_expense``) that actually changes
    the title, Head, tags, type, total or My share sets ``user_edited``, which
    every automated pass honours. Accepting a guess as-is, answering with the
    value the row already has, linking a task or editing a note does not claim
    the row. Posting a row keeps its review question and options in storage (the
    UI shows them only while the row needs review), so undoing an answer can put
    the row back exactly. Automated callers pass ``owner_edit=False``.
    """
    # --- validate everything first -----------------------------------------
    data = dict(data)
    account_answer = data.pop("account_answer", None)
    if account_answer is not None and account_answer not in ACCOUNT_ANSWERS:
        raise ValueError(f"Unsupported account answer: {account_answer}")
    account = (
        await get_account(db, user_id, transaction.account_id) if transaction.account_id else None
    )
    asks_about_account = (
        account is not None
        and account.discovered
        and transaction.status == "needs_review"
        and transaction.review_question == account_review_question(account)
    )
    if account_answer is not None and not asks_about_account:
        # Only a row still asking "Is <bank> ••1234 yours?" can answer it.
        raise ValueError("This row is not asking whether its account is yours.")
    if account_answer == "mine":
        # Confirms the account: every row waiting only on it posts (this one
        # too); a row with another open question asks that one next.
        await _confirm_account(db, user_id, account)
        await db.flush()
        await _sync_bell(db, user_id)
        await db.refresh(transaction)
        _effect()
        return transaction
    duplicate_answer = data.pop("duplicate_answer", None)
    if duplicate_answer is not None:
        candidate = (
            await _staged_candidate_of(db, user_id, transaction.id)
            if transaction.status == "needs_review"
            else None
        )
        reasons = (candidate.review_reasons or []) if candidate is not None else []
        if duplicate_answer != "same" or not reasons or reasons[0] != "possible_duplicate":
            raise ValueError("This row is not asking whether it is a repeat.")
        from app.domains.finance.capture import pipeline  # lazy: capture builds on this

        match = await pipeline._find_match(
            db,
            user_id,
            candidate,
            exclude_candidate_id=candidate.id,
            exclude_transaction_id=transaction.id,
            direction=transaction.direction,
        )
        if match.kind == "none":
            if (
                await pipeline._find_match(
                    db,
                    user_id,
                    candidate,
                    exclude_candidate_id=candidate.id,
                    exclude_transaction_id=transaction.id,
                    direction=transaction.direction,
                    split_by_evidence=False,
                )
            ).kind != "none":
                # The mail evidence proves two payments (#566): "same payment" does not
                # merge them; the row is its own transaction. Another open question
                # keeps it staged on that one instead of posting past it.
                remaining = list(reasons[1:])
                if remaining:
                    candidate.review_reasons = remaining
                    await _ask_next_reason(db, user_id, transaction, remaining[0])
                    await db.flush()
                    await _sync_bell(db, user_id)
                    await db.refresh(transaction)
                    _effect()
                    return transaction
                candidate.status = pipeline.CHOSEN
                candidate.transaction_id = transaction.id
                candidate.reviewed_at = _utcnow()
                return await update_transaction(
                    db, user_id, transaction, {"status": "posted"}, owner_edit=False
                )
            # Never remove the last copy of a payment: the original is gone.
            raise ValueError("The payment this row would repeat is gone; it is not a repeat.")
        # "No, same one": the repeat leaves the feed (restorable like a delete).
        transaction.deleted_at = _utcnow()
        await db.flush()
        await _sync_bell(db, user_id)
        await db.refresh(transaction)
        _effect()
        return transaction
    # "Which account paid ₹X?" answered: the row takes the account; when it also
    # waits on something else it asks that next instead of posting past it.
    next_reasons: list[str] | None = None
    answered = (
        await _staged_candidate_of(db, user_id, transaction.id)
        if data.get("account_id") and transaction.status == "needs_review"
        else None
    )
    if answered is not None and await get_account(db, user_id, data["account_id"]) is None:
        raise ValueError(f"Account '{data['account_id']}' was not found.")
    if answered is not None and (answered.review_reasons or [None])[0] == "no_account":
        next_reasons = list(answered.review_reasons[1:])
        answered.review_reasons = next_reasons
        answered.account_id = data["account_id"]
        if next_reasons:
            data.pop("status", None)
    before_status = transaction.status
    review_options = (
        await _review_options(db, user_id, data["review_options"])
        if "review_options" in data
        else None
    )
    before = _claim_snapshot(transaction)
    had_trip_tag = any(trips.is_trip_tag(tag) for tag in transaction.tags or [])
    for field in _TRANSACTION_NON_NULLABLE:
        if field in data and data[field] is None:
            raise ValueError(f"A transaction's {field.replace('_', ' ')} cannot be blank.")
    if "external_ref" in data:
        await _check_external_ref(
            db,
            user_id,
            transaction.source,
            data.get("external_ref"),
            exclude_id=transaction.id,
        )

    direction = data.get("direction") or transaction.direction
    amount_touched = "amount_minor" in data
    share_touched = "my_share_minor" in data
    amount_minor = int(data["amount_minor"]) if amount_touched else transaction.amount_minor
    if share_touched:
        share_input = data.get("my_share_minor")
    elif amount_touched:
        # Lowering the total below My share must not keep an invalid split;
        # clamp to the new total so the amount invariant holds.
        share_input = min(transaction.my_share_minor, amount_minor)
    else:
        share_input = transaction.my_share_minor
    share = _validate_transaction_amounts(amount_minor, share_input, direction)
    # Only a refund can be cashback: retyping it away clears the flag.
    cashback = bool(data["cashback"]) if data.get("cashback") is not None else transaction.cashback
    if cashback and direction != "refund":
        if data.get("cashback"):
            raise ValueError("Only a refund can be cashback.")
        cashback = False
    flow: str | None = None
    if direction == FAMILY:
        # Becoming family keeps the side of the type the row had; an explicit
        # flow (the owner says which way) wins.
        flow = data.get("flow") or await _family_flow(db, user_id, transaction)
        if flow not in FAMILY_FLOWS:
            raise ValueError("A family row's flow is out (sent) or in (received).")

    account_id = data.get("account_id", transaction.account_id)
    if account_id is not None and await get_account(db, user_id, account_id) is None:
        raise ValueError(f"Account '{account_id}' was not found.")
    counter_account_id = data.get("counter_account_id", transaction.counter_account_id)
    if "counter_account_id" in data or "account_id" in data:
        await _validate_counter_account(db, user_id, counter_account_id, account_id)
    if "task_id" in data:
        task_id = data["task_id"]
        if task_id is not None and await get_owned_task(db, user_id, task_id) is None:
            raise ValueError(f"Task '{task_id}' was not found.")
    else:
        # A stored task link is historical: the tasks domain purges tasks after
        # 30 days by design, so an unrelated correction must not resurrect it.
        task_id = transaction.task_id
    head_touched = "head_id" in data or "head" in data
    head: FinanceHead | None = None
    if head_touched:
        head = await resolve_head(
            db,
            user_id,
            head_id=data.get("head_id"),
            name=data.get("head"),
            create=True,
        )

    # --- mutate the row -----------------------------------------------------
    if head_touched:
        transaction.head_id = head.id if head is not None else None
    if "account_id" in data:
        transaction.account_id = account_id
    if "task_id" in data:
        transaction.task_id = task_id
    if data.get("occurred_on") is not None:
        transaction.occurred_on = data["occurred_on"]
    transaction.direction = direction
    transaction.flow = flow
    if data.get("status") is not None:
        transaction.status = data["status"]
    if data.get("one_off") is not None:
        transaction.one_off = bool(data["one_off"])
    transaction.cashback = cashback
    if "merchant" in data:
        transaction.merchant = _clean_name(data["merchant"]) or None
    if "note" in data:
        new_note = _clean_name(data["note"]) or None
        if owner_edit and new_note != transaction.note:
            # The Note is the owner's comment: after this commits, re-read it for
            # a durable money value (or forget the one it used to state).
            money_values.mark_note_changed(db, user_id, transaction.id)
        transaction.note = new_note
    if "external_ref" in data:
        transaction.external_ref = data.get("external_ref")
    if "title" in data:
        transaction.title = _clean_optional(data["title"])
    if "tags" in data:
        transaction.tags = normalize_tags(data["tags"])
    if "counterparty" in data:
        transaction.counterparty = _clean_optional(data["counterparty"])
    if "counter_account_id" in data:
        transaction.counter_account_id = counter_account_id or None
    if "place" in data:
        transaction.place = normalize_place(data["place"])
    if "review_question" in data:
        transaction.review_question = _clean_optional(data["review_question"])
    if review_options is not None:
        transaction.review_options = review_options
    transaction.amount_minor = amount_minor
    transaction.my_share_minor = share
    if owner_edit and _claim_snapshot(transaction) != before:
        transaction.user_edited = True
    if (
        owner_edit
        and "tags" in data
        and had_trip_tag
        and not any(trips.is_trip_tag(tag) for tag in transaction.tags or [])
    ):
        transaction.trip_opt_out = True  # the owner took the trip off this row
    if (
        owner_edit
        and asks_about_account
        and before_status == "needs_review"
        and transaction.status == "posted"
    ):
        # Answering the account question (not some other question on a row of
        # that account) says the account is theirs.
        await _confirm_account(db, user_id, account)
    if next_reasons:
        await _ask_next_reason(db, user_id, transaction, next_reasons[0])
    await _sync_candidates(
        db, user_id, transaction, before_status=before_status, owner_edit=owner_edit
    )
    await db.flush()
    if retrip and _TRIP_FIELDS & set(data):
        await retrip_owner(db, user_id)
    if (before_status == "needs_review" or transaction.status == "needs_review") and (
        _QUESTION_FIELDS & set(data)
    ):
        # Only a write that can stage, answer or re-key a question (or change
        # what its bell line says) touches the bell; a note never does.
        await _sync_bell(db, user_id)
    await db.refresh(transaction)
    _effect()
    return transaction


# The fields whose change can open, close, re-key or reword a Money question.
_QUESTION_FIELDS = {
    "status",
    "account_id",
    "review_question",
    "review_options",
    "amount_minor",
    "occurred_on",
}


_TRIP_FIELDS = {"place", "occurred_on", "status", "direction", "merchant", "title", "tags"}


async def soft_delete_transaction(
    db: AsyncSession, transaction: FinanceTransaction
) -> FinanceTransaction:
    transaction.deleted_at = _utcnow()
    await db.flush()
    await money_values.forget_for_transaction(db, transaction.user_id, transaction)
    await retrip_owner(db, transaction.user_id)
    await _sync_bell(db, transaction.user_id)
    await db.refresh(transaction)
    _effect()
    return transaction


async def restore_transaction(
    db: AsyncSession, transaction: FinanceTransaction
) -> FinanceTransaction:
    deleted_at = transaction.deleted_at
    transaction.deleted_at = None
    await db.flush()
    await money_values.restore_for_transaction(db, transaction.user_id, transaction, deleted_at)
    await retrip_owner(db, transaction.user_id)
    await _sync_bell(db, transaction.user_id)
    await db.refresh(transaction)
    _effect()
    return transaction


async def restore_owner_flags(
    db: AsyncSession,
    transaction: FinanceTransaction,
    *,
    user_edited: bool | None = None,
    trip_opt_out: bool | None = None,
) -> FinanceTransaction:
    """Put back the two flags an owner edit sets, for an undo that restores the edit.

    ``update_transaction`` only ever sets them (an owner change claims the row);
    undoing that change is the one caller allowed to clear them again.
    """
    if user_edited is not None:
        transaction.user_edited = user_edited
    if trip_opt_out is not None:
        transaction.trip_opt_out = trip_opt_out
    await db.flush()
    _effect()
    return transaction


# --- Spending reads -----------------------------------------------------------


async def month_spend(db: AsyncSession, user_id: str, day: date) -> tuple[int, int]:
    """``(net total, net one-off)`` for the local month containing ``day``."""
    start = windows.month_start(day)
    end = windows.month_end_exclusive(day)
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.direction.in_(_SPENDING_DIRECTIONS),
            FinanceTransaction.status != "needs_review",
            FinanceTransaction.occurred_on >= start,
            FinanceTransaction.occurred_on < end,
        )
    )
    rows = list(result.scalars().all())
    total = sum(_net_spend(row.direction, row.my_share_minor) for row in rows)
    one_off = sum(_net_spend(row.direction, row.my_share_minor) for row in rows if row.one_off)
    return total, one_off


async def head_monthly_spend(
    db: AsyncSession, user_id: str, head_id: str, day: date, months: int
) -> list[int]:
    """The Head's net My share for each of the ``months`` complete months before
    ``day``'s month (oldest first). Live, posted, non-One-off rows only, so a past
    One-off never inflates the baseline a new one is judged against."""
    month = windows.month_start(day)
    starts = [windows.add_months(month, -offset) for offset in range(months, 0, -1)]
    result = await db.execute(
        select(
            FinanceTransaction.occurred_on,
            FinanceTransaction.direction,
            FinanceTransaction.my_share_minor,
        ).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.head_id == head_id,
            _head_attributed(),
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.status == "posted",
            FinanceTransaction.one_off.is_(False),
            FinanceTransaction.direction.in_(_SPENDING_DIRECTIONS),
            FinanceTransaction.occurred_on >= starts[0],
            FinanceTransaction.occurred_on < month,
        )
    )
    totals = dict.fromkeys(starts, 0)
    for occurred_on, direction, my_share_minor in result.all():
        key = windows.month_start(occurred_on)
        totals[key] += _net_spend(direction, my_share_minor)
    return [totals[start] for start in starts]


def _spending_conditions(
    user_id: str, date_from: date, date_to: date, **filters
) -> list[ColumnElement[bool]]:
    """The feed's filter over ``[date_from, date_to]`` plus the spending rules:
    only spending types, and no unanswered (``needs_review``) rows. A ``direction``
    filter therefore intersects with spending (an investment filter is all zero)."""
    return [
        *_transaction_conditions(user_id, date_from=date_from, date_to=date_to, **filters),
        FinanceTransaction.direction.in_(_SPENDING_DIRECTIONS),
        FinanceTransaction.status != "needs_review",
    ]


async def probably_spending(
    db: AsyncSession,
    user_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    **filters,
) -> dict[str, ProbablySpending]:
    """The labelled estimate of waiting rows, keyed ``YYYY-MM`` (My share, count).

    Never part of Spent. The feed's filters apply, then only ``needs_review``
    expenses whose staged candidate and text pass ``probably_spending.qualifies``;
    a ``posted`` or non-expense filter therefore yields nothing."""
    result = await db.execute(
        select(FinanceTransaction, FinanceCaptureCandidate.review_reasons)
        .join(
            FinanceCaptureCandidate,
            and_(
                FinanceCaptureCandidate.transaction_id == FinanceTransaction.id,
                FinanceCaptureCandidate.user_id == user_id,
                FinanceCaptureCandidate.status == "staged",
            ),
        )
        .where(
            *_transaction_conditions(user_id, date_from=date_from, date_to=date_to, **filters),
            FinanceTransaction.status == "needs_review",
            FinanceTransaction.direction == "expense",
        )
    )
    # A row may carry several staged candidates: every reason on any of them counts.
    rows: dict[str, FinanceTransaction] = {}
    reasons_by_row: dict[str, list[str]] = {}
    for row, reasons in result.all():
        rows[row.id] = row
        reasons_by_row.setdefault(row.id, []).extend(reasons or [])
    totals: dict[str, ProbablySpending] = {}
    for row in rows.values():
        if not qualifies(
            direction=row.direction,
            reasons=reasons_by_row[row.id],
            counterparty=row.counterparty,
            merchant=row.merchant,
            title=row.title,
            tags=row.tags,
        ):
            continue
        key = f"{row.occurred_on.year:04d}-{row.occurred_on.month:02d}"
        old = totals.get(key, ProbablySpending(0, 0))
        totals[key] = ProbablySpending(old.minor + row.my_share_minor, old.count + 1)
    return totals


async def _payee_charges(
    db: AsyncSession, user_id: str, date_from: date, date_to: date
) -> list[recurring.Charge]:
    """The owner's posted spending rows in ``[date_from, date_to]``, one ``Charge`` each.

    Owner-scoped, not deleted, ``posted`` (an unanswered ``needs_review`` row is not
    a charge yet), spending directions only. One-off rows are included: the detector
    is about the payee's cadence and trends decide precedence. A row with no payee
    key is skipped. ``wording`` joins the row's text and its Head's name.
    """
    result = await db.execute(
        select(FinanceTransaction, FinanceHead.name)
        .outerjoin(FinanceHead, FinanceHead.id == FinanceTransaction.head_id)
        .where(
            *_spending_conditions(user_id, date_from, date_to),
            FinanceTransaction.status == "posted",
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    charges: list[recurring.Charge] = []
    for row, head_name in result.all():
        payee = _row_payee(row)
        if payee is None:
            continue
        key, label = payee
        wording = " ".join(
            part
            for part in (row.title, row.merchant, row.counterparty, row.note, head_name)
            if part
        )
        charges.append(
            recurring.Charge(
                match_key=key,
                label=label,
                occurred_on=row.occurred_on,
                direction=row.direction,
                my_share_minor=row.my_share_minor,
                head_id=row.head_id,
                wording=wording,
            )
        )
    return charges


async def recurring_payees(
    db: AsyncSession, user_id: str, *, as_of: date | None = None
) -> list[recurring.RecurringPayee]:
    """The payees that charge on a monthly or yearly cadence, derived from history.

    For two callers. Trends (#517) builds its Recurring set from the ``match_key``
    of payees where ``is_recurring``; it can call ``recurring.detect`` per month with
    that month's end as ``as_of`` over charges loaded once. Suggested Bills (#519)
    also uses the ``likely_yearly`` candidates (``is_recurring`` False).
    ``next_expected_on`` is one cycle after the last charge and may be before
    ``as_of`` when a charge is late.

    ``as_of`` defaults to the user-local today. History is the
    ``recurring.HISTORY_MONTHS`` months ending with ``as_of``'s month. Nothing is
    stored: it is recomputed from the ledger on every call.
    """
    day = as_of or await today(db, user_id)
    first = windows.recent_month_starts(day, recurring.HISTORY_MONTHS)[0]
    charges = await _payee_charges(db, user_id, first, day)
    return recurring.detect(charges, as_of=day)


async def spending_by_head(
    db: AsyncSession,
    user_id: str,
    day: date,
    *,
    recurring_keys: set[str] | frozenset[str] = frozenset(),
    **filters,
) -> tuple[int, list[TrendHead]]:
    """The month's net spending grouped by Head, plus a "Not sorted yet" row.

    ``filters`` are the feed's list filters (head, tag, direction, ...).
    ``recurring_keys`` are the payee keys that were Recurring that month: a
    non-one-off row of one counts into the Head's ``recurring_minor`` (#517)."""
    start = windows.month_start(day)
    end = windows.month_end_exclusive(start)
    result = await db.execute(
        select(
            FinanceTransaction.head_id,
            FinanceTransaction.direction,
            FinanceTransaction.my_share_minor,
            FinanceTransaction.one_off,
            FinanceTransaction.counterparty,
            FinanceTransaction.merchant,
        ).where(
            *_spending_conditions(user_id, start, _last_day(end), **filters),
            _head_attributed(),
        )
    )
    totals: dict[str | None, int] = {}
    one_offs: dict[str | None, int] = {}
    recurrings: dict[str | None, int] = {}
    for head_id, direction, my_share_minor, one_off, counterparty, merchant in result.all():
        amount = _net_spend(direction, my_share_minor)
        totals[head_id] = totals.get(head_id, 0) + amount
        if one_off:
            one_offs[head_id] = one_offs.get(head_id, 0) + amount
        elif payee_key_of(counterparty, merchant) in recurring_keys:
            recurrings[head_id] = recurrings.get(head_id, 0) + amount
    head_ids = {head_id for head_id in totals if head_id}
    names: dict[str, str] = {}
    if head_ids:
        heads = await db.execute(
            select(FinanceHead.id, FinanceHead.name).where(
                FinanceHead.user_id == user_id, FinanceHead.id.in_(head_ids)
            )
        )
        names = {row[0]: row[1] for row in heads.all()}
    rows = [
        TrendHead(
            head_id=head_id,
            name=names.get(head_id, "Unknown Head") if head_id else "Not sorted yet",
            total_minor=total,
            one_off_minor=one_offs.get(head_id, 0),
            recurring_minor=recurrings.get(head_id, 0),
        )
        for head_id, total in totals.items()
    ]
    rows.sort(key=lambda row: (-row.total_minor, row.name.lower()))
    total = sum(row.total_minor for row in rows)
    return total, rows


def _last_day(end_exclusive: date) -> date:
    return date.fromordinal(end_exclusive.toordinal() - 1)


async def _recurring_keys_by_month(
    db: AsyncSession, user_id: str, starts: list[date], day: date
) -> dict[str, set[str]]:
    """Per ``YYYY-MM``, the payee keys that were Recurring (monthly or yearly) then.

    Judged from the whole ledger (not the chart's filter) as of each month's end,
    capped at ``day``, so a subscription that has since stopped still reads as
    Recurring in the months it ran. "Likely yearly" is not Recurring. Charges are
    loaded once for the longest look-back."""
    first = windows.recent_month_starts(starts[0], recurring.HISTORY_MONTHS)[0]
    last = min(_last_day(windows.month_end_exclusive(starts[-1])), day)
    charges = await _payee_charges(db, user_id, first, last)
    keys: dict[str, set[str]] = {}
    for start in starts:
        as_of = min(_last_day(windows.month_end_exclusive(start)), day)
        keys[f"{start.year:04d}-{start.month:02d}"] = {
            payee.match_key
            for payee in recurring.detect(charges, as_of=as_of)
            if payee.is_recurring
        }
    return keys


async def trends(
    db: AsyncSession,
    user_id: str,
    *,
    months: int = 6,
    as_of: date | None = None,
    **filters,
) -> TrendsResponse:
    """Monthly net spending over the feed's filter (``filters`` as in
    ``list_transactions``); the by-Head split and current-month totals follow it.

    Each month is split into Recurring (a monthly or yearly payee, #524), One-off
    (the row's flag wins) and Everyday (the rest); the three sum to the total."""
    day = as_of or await today(db, user_id)
    starts = windows.recent_month_starts(day, months)
    range_end = _last_day(windows.month_end_exclusive(starts[-1]))
    result = await db.execute(
        select(
            FinanceTransaction.occurred_on,
            FinanceTransaction.direction,
            FinanceTransaction.my_share_minor,
            FinanceTransaction.one_off,
            FinanceTransaction.counterparty,
            FinanceTransaction.merchant,
        ).where(*_spending_conditions(user_id, starts[0], range_end, **filters))
    )
    recurring_keys = await _recurring_keys_by_month(db, user_id, starts, day)
    buckets: dict[str, dict[str, int]] = {
        f"{start.year:04d}-{start.month:02d}": {
            "total": 0,
            "one_off": 0,
            "recurring": 0,
        }
        for start in starts
    }
    for occurred_on, direction, my_share_minor, one_off, counterparty, merchant in result.all():
        key = f"{occurred_on.year:04d}-{occurred_on.month:02d}"
        bucket = buckets.get(key)
        if bucket is None:
            continue
        amount = _net_spend(direction, my_share_minor)
        bucket["total"] += amount
        if one_off:
            bucket["one_off"] += amount
        elif payee_key_of(counterparty, merchant) in recurring_keys[key]:
            bucket["recurring"] += amount
    current_key = f"{day.year:04d}-{day.month:02d}"
    estimate = await probably_spending(
        db, user_id, date_from=starts[0], date_to=range_end, **filters
    )
    none = ProbablySpending(0, 0)
    _, by_head = await spending_by_head(
        db, user_id, day, recurring_keys=recurring_keys[current_key], **filters
    )
    current = buckets.get(current_key, {"total": 0, "one_off": 0, "recurring": 0})
    return TrendsResponse(
        total=[
            TrendMonth(
                month=key,
                total_minor=buckets[key]["total"],
                one_off_minor=buckets[key]["one_off"],
                recurring_minor=buckets[key]["recurring"],
                everyday_minor=buckets[key]["total"]
                - buckets[key]["one_off"]
                - buckets[key]["recurring"],
                probably_spending_minor=estimate.get(key, none).minor,
                probably_spending_count=estimate.get(key, none).count,
            )
            for key in buckets
        ],
        by_head=by_head,
        current_month_total_minor=current["total"],
        current_month_one_off_minor=current["one_off"],
        current_month_recurring_minor=current["recurring"],
        current_month_everyday_minor=current["total"] - current["one_off"] - current["recurring"],
        current_month_probably_spending_minor=estimate.get(current_key, none).minor,
        current_month_probably_spending_count=estimate.get(current_key, none).count,
    )


# --- Month cash flow ----------------------------------------------------------


def parse_month(value: str) -> date:
    """``YYYY-MM`` → the first day of that month; a clear ValueError otherwise."""
    try:
        year_text, month_text = value.split("-")
        start = date(int(year_text), int(month_text), 1)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"'{value}' is not a month (YYYY-MM).") from exc
    if len(year_text) != 4 or len(month_text) != 2:
        raise ValueError(f"'{value}' is not a month (YYYY-MM).")
    return start


def month_bounds(value: str) -> tuple[date, date]:
    """``YYYY-MM`` → its inclusive ``(first day, last day)``, for list filters."""
    start = parse_month(value)
    end = windows.month_end_exclusive(start)
    return start, date.fromordinal(end.toordinal() - 1)


async def month_cash_flow(
    db: AsyncSession, user_id: str, *, month: str | None = None, as_of: date | None = None
) -> MonthResponse:
    """One local month: Spent · Invested · Came in · Moved between yours · Family.

    Spent is Expense My share minus refunds (the same rule as trends and
    Available's month spend); investments, income and transfers each have their
    own figure and never touch Spent. Family money is never Spent or Came in: it
    is two figures, sent and received, kept apart rather than netted.
    ``by_head`` and ``top_tags`` are spending only (``by_head`` leaves cashback out: it belongs
    to no Head); ``invested_by_platform``
    groups investments by counterparty, falling back to the merchant, then the
    account name. A ``needs_review`` row counts in none of them until answered;
    its total amount is ``needs_review_minor``.
    """
    start = parse_month(month) if month else windows.month_start(as_of or await today(db, user_id))
    end = windows.month_end_exclusive(start)
    settings = await get_settings(db, user_id)
    result = await db.execute(
        select(FinanceTransaction).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.occurred_on >= start,
            FinanceTransaction.occurred_on < end,
        )
    )
    rows = list(result.scalars().all())
    account_names: dict[str, str] = {}
    account_ids = {row.account_id for row in rows if row.account_id}
    if account_ids:
        accounts = await db.execute(
            select(FinanceAccount.id, FinanceAccount.name).where(
                FinanceAccount.user_id == user_id, FinanceAccount.id.in_(account_ids)
            )
        )
        account_names = {row[0]: row[1] for row in accounts.all()}

    spent = invested = income = moved = needs_review = needs_review_minor = 0
    probably = (await probably_spending(db, user_id, date_from=start, date_to=_last_day(end))).get(
        f"{start.year:04d}-{start.month:02d}", ProbablySpending(0, 0)
    )
    family_sent = family_received = 0
    by_head: dict[str | None, int] = {}
    platforms: dict[str, dict] = {}
    tags: dict[str, dict] = {}
    for row in rows:
        if row.status == "needs_review":
            # An unanswered row's type is still a guess, so it counts in no
            # figure until the owner answers — only in "waiting on you".
            needs_review += 1
            needs_review_minor += row.amount_minor
            continue
        if row.direction in _SPENDING_DIRECTIONS:
            amount = _net_spend(row.direction, row.my_share_minor)
            spent += amount
            if not row.cashback:
                by_head[row.head_id] = by_head.get(row.head_id, 0) + amount
            for tag in row.tags or []:
                bucket = tags.setdefault(
                    tag, {"spent": 0, "first": row.occurred_on, "last": row.occurred_on}
                )
                bucket["spent"] += amount
                bucket["first"] = min(bucket["first"], row.occurred_on)
                bucket["last"] = max(bucket["last"], row.occurred_on)
        elif row.direction == "investment":
            invested += row.amount_minor
            platform = (
                row.counterparty
                or row.merchant
                or (account_names.get(row.account_id) if row.account_id else None)
                or "Other"
            )
            # Group spellings of one platform ("Zerodha", "ZERODHA BROKING LTD"
            # vs "Zerodha Broking") on the payee key; show its most common name.
            key = payee_match_key(platform) or platform.strip().lower()
            bucket = platforms.setdefault(key, {"amount": 0, "names": Counter()})
            bucket["amount"] += row.amount_minor
            bucket["names"][platform] += 1
        elif row.direction == "income":
            income += row.amount_minor
        elif row.direction == "transfer":
            moved += row.amount_minor
        elif row.direction == FAMILY:
            if side_of_direction(FAMILY, row.flow) == "in":
                family_received += row.amount_minor
            else:
                family_sent += row.amount_minor

    head_names: dict[str, str] = {}
    head_ids = {head_id for head_id in by_head if head_id}
    if head_ids:
        heads = await db.execute(
            select(FinanceHead.id, FinanceHead.name).where(
                FinanceHead.user_id == user_id, FinanceHead.id.in_(head_ids)
            )
        )
        head_names = {row[0]: row[1] for row in heads.all()}
    head_rows = [
        MonthHead(
            head_id=head_id,
            name=head_names.get(head_id, "Unknown Head") if head_id else "Not sorted yet",
            spent_minor=total,
        )
        for head_id, total in by_head.items()
    ]
    head_rows.sort(key=lambda row: (-row.spent_minor, row.name.lower()))
    platform_rows = sorted(
        (
            # Counter.most_common keeps first-seen order on ties.
            MonthPlatform(
                platform=bucket["names"].most_common(1)[0][0], amount_minor=bucket["amount"]
            )
            for bucket in platforms.values()
        ),
        key=lambda row: (-row.amount_minor, row.platform.lower()),
    )
    tag_rows = sorted(
        (
            MonthTag(tag=tag, spent_minor=b["spent"], first_on=b["first"], last_on=b["last"])
            for tag, b in tags.items()
        ),
        key=lambda row: (-row.spent_minor, row.tag),
    )[:_TOP_TAGS]
    return MonthResponse(
        month=f"{start.year:04d}-{start.month:02d}",
        currency=settings.currency,
        spent_minor=spent,
        invested_minor=invested,
        income_minor=income,
        moved_minor=moved,
        family_sent_minor=family_sent,
        family_received_minor=family_received,
        needs_review_count=needs_review,
        needs_review_minor=needs_review_minor,
        probably_spending_minor=probably.minor,
        probably_spending_count=probably.count,
        by_head=head_rows,
        invested_by_platform=platform_rows,
        top_tags=tag_rows,
    )


# --- Payee rules --------------------------------------------------------------


async def list_payee_rules(db: AsyncSession, user_id: str) -> list[FinancePayeeRule]:
    result = await db.execute(
        select(FinancePayeeRule)
        .where(FinancePayeeRule.user_id == user_id)
        .order_by(FinancePayeeRule.label, FinancePayeeRule.match_key)
    )
    return list(result.scalars().all())


async def get_payee_rule(db: AsyncSession, user_id: str, rule_id: str) -> FinancePayeeRule | None:
    result = await db.execute(
        select(FinancePayeeRule).where(
            FinancePayeeRule.user_id == user_id, FinancePayeeRule.id == rule_id
        )
    )
    return result.scalar_one_or_none()


async def find_payee_rule(
    db: AsyncSession, user_id: str, payee: str | None
) -> FinancePayeeRule | None:
    """The owner's rule for a raw payee string, matched on its normalised key."""
    key = payee_match_key(payee)
    if key is None:
        return None
    result = await db.execute(
        select(FinancePayeeRule).where(
            FinancePayeeRule.user_id == user_id, FinancePayeeRule.match_key == key
        )
    )
    return result.scalar_one_or_none()


async def _rule_key(
    db: AsyncSession, user_id: str, raw: str, *, exclude_id: str | None = None
) -> str:
    key = payee_match_key(raw)
    if key is None:
        raise ValueError("That payee has nothing identifying left to match on.")
    statement = select(FinancePayeeRule.id).where(
        FinancePayeeRule.user_id == user_id, FinancePayeeRule.match_key == key
    )
    if exclude_id is not None:
        statement = statement.where(FinancePayeeRule.id != exclude_id)
    if (await db.execute(statement)).scalar_one_or_none() is not None:
        raise ValueError(f"A rule for '{key}' already exists.")
    return key


async def _write_rule(
    db: AsyncSession, rule: FinancePayeeRule, key: str, values: dict, *, add: bool = False
) -> None:
    """Apply ``values`` and flush inside a savepoint, so a racing writer of the
    same key is a 400 and the session stays usable.

    The pre-check in ``_rule_key`` gives the friendly message; the unique
    constraint is the guarantee when two requests race past it. The values are
    set *inside* the savepoint because opening one flushes pending changes.
    """
    try:
        async with db.begin_nested():
            for field, value in values.items():
                setattr(rule, field, value)
            if add:
                db.add(rule)
            await db.flush()
    except IntegrityError as exc:
        raise ValueError(f"A rule for '{key}' already exists.") from exc


async def create_payee_rule(db: AsyncSession, user_id: str, data: dict) -> FinancePayeeRule:
    raw = _clean_name(data.get("match_key"))
    key = await _rule_key(db, user_id, raw)
    head_id = data.get("head_id")
    if head_id and await get_head(db, user_id, head_id) is None:
        raise ValueError(f"Head '{head_id}' was not found.")
    tags = data.get("tags")
    rule = FinancePayeeRule(
        user_id=user_id,
        match_key=key,
        label=_clean_name(data.get("label")) or raw,
        head_id=head_id or None,
        direction=data.get("direction"),
        tags=normalize_tags(tags) if tags is not None else None,
        title=_clean_optional(data.get("title")),
    )
    await _write_rule(db, rule, key, {}, add=True)
    await db.refresh(rule)
    _effect()
    return rule


async def update_payee_rule(
    db: AsyncSession, user_id: str, rule: FinancePayeeRule, data: dict
) -> FinancePayeeRule:
    if "label" in data and not _clean_name(data["label"]):
        raise ValueError("A rule needs a label.")
    key = rule.match_key
    if data.get("match_key") is not None:
        key = await _rule_key(db, user_id, _clean_name(data["match_key"]), exclude_id=rule.id)
    if data.get("head_id") and await get_head(db, user_id, data["head_id"]) is None:
        raise ValueError(f"Head '{data['head_id']}' was not found.")
    values: dict = {"match_key": key}
    if "label" in data:
        values["label"] = _clean_name(data["label"])
    if "head_id" in data:
        values["head_id"] = data["head_id"] or None
    if "direction" in data:
        values["direction"] = data["direction"]
    if "tags" in data:
        values["tags"] = normalize_tags(data["tags"]) if data["tags"] is not None else None
    if "title" in data:
        values["title"] = _clean_optional(data["title"])
    await _write_rule(db, rule, key, values)
    await db.refresh(rule)
    _effect()
    return rule


async def delete_payee_rule(db: AsyncSession, rule: FinancePayeeRule) -> None:
    """Remove a rule. Rules are forward-looking: past rows are never touched."""
    await db.delete(rule)
    await db.flush()
    _effect()


# --- "Always for this payee" (#357) ---------------------------------------------

RULE_UNDO_TTL = timedelta(hours=24)
RULE_FIELDS = ("head_id", "direction", "tags", "title")
_RULE_STATE_FIELDS = ("match_key", "label", "head_id", "direction", "tags", "title")


def _row_payee(transaction: FinanceTransaction) -> tuple[str, str] | None:
    """``(match key, label)`` of a row: its counterparty, else its merchant."""
    for raw in (transaction.counterparty, transaction.merchant):
        key = payee_match_key(raw)
        if key is not None:
            return key, _clean_name(raw)
    return None


def rule_values(transaction: FinanceTransaction) -> dict:
    """A row's current values of the fields a payee rule can learn."""
    return _values_of(transaction, RULE_FIELDS)


def payee_key_of(counterparty: str | None, merchant: str | None) -> str | None:
    """The normalised payee key of a row's counterparty, else its merchant."""
    for raw in (counterparty, merchant):
        key = payee_match_key(raw)
        if key is not None:
            return key
    return None


def row_payee_key(transaction: FinanceTransaction) -> str | None:
    """The normalised payee key a row would teach or match a rule on, if any."""
    return payee_key_of(transaction.counterparty, transaction.merchant)


def rule_retypes(rule_direction: str, row: FinanceTransaction) -> bool:
    """Whether a payee rule's type may be re-applied to ``row``.

    A type stays on its side of the money flow: a refund or income row never
    becomes spending (or the reverse) because a payee's other rows were
    corrected, and a family row's side is its ``flow``. Family is both sides by
    nature, so a family rule retypes the payee's expenses, income and transfers
    either way, but never a refund (a merchant's money back) or an investment.
    """
    if rule_direction == FAMILY:
        return row.direction in _FAMILY_RETYPABLE
    return side_of_direction(rule_direction) == side_of_direction(row.direction, row.flow)


def _values_of(obj, fields) -> dict:
    values = {}
    for field in fields:
        value = getattr(obj, field)
        values[field] = list(value) if isinstance(value, list) else value
    return values


async def apply_rule_from_transaction(
    db: AsyncSession,
    user_id: str,
    transaction: FinanceTransaction,
    *,
    fields: Sequence[str] | None = None,
) -> tuple[FinancePayeeRule, int, str]:
    """Teach the owner's rule for this row's payee and re-apply it to history.

    The rule learns only ``fields`` (default Head, type and tags; the title only
    when asked) from the row's *current* values, and never overwrites what it
    already knows with an empty value. It is then re-applied, all time, to the
    owner's other live, not-``user_edited`` rows of the same payee without
    claiming them. A row's type is never moved across the inflow/outflow
    boundary (a family rule retypes either side but never a refund or an
    investment, see :func:`rule_retypes`). A row that was asking a question
    keeps asking, with the fields filled in, except one case: when the source
    row is posted (the owner just answered it), the payee's other waiting rows
    that share its payee question (``review_queue.payee_group_key``: a type
    question on the same side, never an account question, a question about one
    payment or a row the owner edited) are answered too, posted with a
    status-only update that never claims them. Undo puts them back to waiting.
    Returns ``(rule, applied_count, undo_token)``.
    """
    from app.domains.finance import review_queue  # lazy: review_queue builds on this

    payee = _row_payee(transaction)
    if payee is None:
        raise ValueError("That payee has nothing identifying left to match on.")
    key, label = payee
    learn = set(fields) if fields is not None else {"head_id", "direction", "tags"}
    if not learn <= set(RULE_FIELDS):
        raise ValueError("Unknown rule field.")
    learned: dict = {}
    if "head_id" in learn and transaction.head_id:
        learned["head_id"] = transaction.head_id
    if "direction" in learn and transaction.direction:
        learned["direction"] = transaction.direction
    if "tags" in learn and transaction.tags:
        learned["tags"] = list(transaction.tags)
    if "title" in learn and transaction.title:
        learned["title"] = transaction.title

    await _purge_expired_rule_undos(db, user_id)
    rule = (
        await db.execute(
            select(FinancePayeeRule).where(
                FinancePayeeRule.user_id == user_id, FinancePayeeRule.match_key == key
            )
        )
    ).scalar_one_or_none()
    if rule is None and not learned:
        raise ValueError("There is nothing to teach from that expense yet.")
    rule_before = _values_of(rule, _RULE_STATE_FIELDS) if rule is not None else None
    # ``key`` is already normalised: it goes in as stored, never through
    # ``payee_match_key`` again (a VPA key would not survive a second pass).
    if rule is None:
        rule = FinancePayeeRule(user_id=user_id, match_key=key, label=label)
        await _write_rule(db, rule, key, learned, add=True)
    elif learned:
        await _write_rule(db, rule, key, learned)
    await db.refresh(rule)
    rule_after = _values_of(rule, _RULE_STATE_FIELDS)

    candidates = (
        (
            await db.execute(
                select(FinanceTransaction).where(
                    FinanceTransaction.user_id == user_id,
                    FinanceTransaction.id != transaction.id,
                    FinanceTransaction.deleted_at.is_(None),
                    FinanceTransaction.user_edited.is_(False),
                    or_(
                        FinanceTransaction.counterparty.is_not(None),
                        FinanceTransaction.merchant.is_not(None),
                    ),
                )
            )
        )
        .scalars()
        .all()
    )
    snapshots: list[dict] = []
    answers_group = transaction.status == "posted"
    source_incoming = review_queue.incoming_side(transaction)
    for row in candidates:
        row_payee = _row_payee(row)
        if row_payee is None or row_payee[0] != key:
            continue
        group_key = review_queue.payee_group_key(row) if row.status == "needs_review" else None
        answered = answers_group and group_key is not None and group_key[1] == source_incoming
        wanted: dict = {}
        if rule.head_id is not None:
            wanted["head_id"] = rule.head_id
        if rule.direction is not None and rule_retypes(rule.direction, row):
            wanted["direction"] = rule.direction
            # A row that becomes family keeps its side; any other type has none.
            wanted["flow"] = (
                await _family_flow(db, user_id, row) if rule.direction == FAMILY else None
            )
            if rule.direction not in _SPENDING_DIRECTIONS:
                wanted["my_share_minor"] = row.amount_minor
        if rule.tags is not None:
            wanted["tags"] = list(rule.tags)
        if rule.title is not None:
            wanted["title"] = rule.title
        before = _values_of(row, wanted)
        changes = {field: value for field, value in wanted.items() if before[field] != value}
        if not changes and not answered:
            continue
        snapshot = {
            "id": row.id,
            "before": {field: before[field] for field in changes},
            "after": dict(changes),
        }
        if answered:
            snapshot["before"]["status"] = "needs_review"
            snapshot["after"]["status"] = "posted"
        snapshots.append(snapshot)
        for field, value in changes.items():
            setattr(row, field, value)
        if answered:
            await update_transaction(db, user_id, row, {"status": "posted"})
    await db.flush()

    undo = FinanceRuleUndo(
        user_id=user_id,
        rule_id=rule.id,
        rule_before={"before": rule_before, "after": rule_after},
        rows=snapshots,
        expires_at=_utcnow() + RULE_UNDO_TTL,
    )
    db.add(undo)
    await db.flush()
    await _sync_bell(db, user_id)
    _effect()
    return rule, len(snapshots), undo.id


async def _purge_expired_rule_undos(db: AsyncSession, user_id: str) -> None:
    expired = (
        (
            await db.execute(
                select(FinanceRuleUndo).where(
                    FinanceRuleUndo.user_id == user_id,
                    FinanceRuleUndo.expires_at < _utcnow(),
                )
            )
        )
        .scalars()
        .all()
    )
    for undo in expired:
        await db.delete(undo)
    await db.flush()


async def undo_rule_application(db: AsyncSession, user_id: str, token: str) -> bool:
    """Restore what a rule application changed, once, field by field.

    A field is put back only while it still holds the value the application
    wrote, so anything the owner (or a newer rule application) changed since
    stays. Returns ``False`` when the token is unknown, someone else's, used or
    expired. A row the owner edited or deleted since is left alone; a rule
    that was changed or deleted since is not deleted or resurrected.
    """
    undo = (
        await db.execute(
            select(FinanceRuleUndo).where(
                FinanceRuleUndo.user_id == user_id, FinanceRuleUndo.id == token
            )
        )
    ).scalar_one_or_none()
    if undo is None:
        return False
    expired = undo.expires_at < _utcnow()
    snapshots = list(undo.rows or [])
    rule_states = undo.rule_before or {}
    rule_id = undo.rule_id
    await db.delete(undo)
    await db.flush()
    if expired:
        return False

    for snap in snapshots:
        row = await get_transaction(db, user_id, snap["id"])
        if row is None or row.user_edited:
            continue
        restored: set[str] = set()
        for field, old in snap["before"].items():
            if field in ("flow", "status"):
                continue  # a side goes back only with its type; status is put back below
            current = getattr(row, field)
            current = list(current) if isinstance(current, list) else current
            if current == snap["after"][field]:
                setattr(row, field, old)
                restored.add(field)
        if "status" in snap["before"] and row.status == snap["after"]["status"]:
            # A waiting row the rule answered goes back to asking (through the
            # service, so its capture candidate reopens with it).
            await update_transaction(db, user_id, row, {"status": snap["before"]["status"]})
        if "direction" in restored and "flow" in snap["before"]:
            row.flow = snap["before"]["flow"]
        if row.direction != FAMILY:
            row.flow = None
        elif row.flow not in FAMILY_FLOWS:
            row.flow = "out"

    rule = await get_payee_rule(db, user_id, rule_id)
    before, after = rule_states.get("before"), rule_states.get("after") or {}
    if rule is not None:
        now = _values_of(rule, _RULE_STATE_FIELDS)
        if before is None:
            if now == after:
                await db.delete(rule)
        else:
            for field, old in before.items():
                if now[field] == after.get(field):
                    setattr(rule, field, old)
    await db.flush()
    await _sync_bell(db, user_id)
    _effect()
    return True


# --- Available ----------------------------------------------------------------


async def get_overview(
    db: AsyncSession, user_id: str, *, as_of: date | None = None
) -> OverviewResponse:
    """The one itemised Available read: every component plus its explaining rows."""
    settings = await get_settings(db, user_id)
    day = as_of or await today(db, user_id)
    window_end = windows.next_payday(day, settings.payday_day)
    accounts = await list_accounts(db, user_id)
    # Available sums only bank and credit-card accounts. A ``loan`` account is a
    # liability (its balance is the amount outstanding): it is neither money on hand
    # nor a card due, and a payment to it is a transfer, so it never changes Available.
    money_on_hand = sum(account.balance_minor for account in accounts if account.kind == "bank")
    # The window after this one (#558): payday → the following payday, for "after salary".
    next_end = windows.next_payday(window_end, settings.payday_day)

    # Card bills (#558) are Bills on the card, derived on read: one read covers both
    # windows, split by due date. A card *balance* is never subtracted; only its bills
    # are, and a ``paid`` one is listed but never counted (the bank balance already
    # dropped by the payment, AC9).
    card_rows = await card_bills.bills_for(db, user_id, today=day, through=next_end)
    now_cards = [row for row in card_rows if row.due_on <= window_end]
    next_cards = [row for row in card_rows if row.due_on > window_end]
    card_dues = _unpaid_total(now_cards)

    declared = await list_bills(db, user_id)
    declared_now = await _declared_bills_due(db, user_id, declared, day, day, window_end)
    bills_due = _unpaid_total(declared_now)
    bill_rows = _sorted_bills([*declared_now, *now_cards])

    planned_rows: list[PlannedTaskResponse] = []
    planned_total = 0
    budgets_result = await db.execute(
        select(FinanceTaskBudget).where(FinanceTaskBudget.user_id == user_id)
    )
    budgets = {budget.task_id: budget for budget in budgets_result.scalars().all()}
    if budgets:
        open_tasks = await open_tasks_dated_through(db, user_id, window_end)
        for task in open_tasks:
            budget = budgets.get(task.id)
            if budget is None:
                continue
            due_on = task.scheduled_date or task.due_date
            planned_total += budget.planned_minor
            planned_rows.append(
                PlannedTaskResponse(
                    task_id=task.id,
                    title=task.title,
                    planned_minor=budget.planned_minor,
                    due_on=due_on,
                    head_id=budget.planned_head_id,
                )
            )
    planned_rows.sort(key=lambda row: (row.due_on or date.max, row.title.lower()))

    month_total, month_one_off = await month_spend(db, user_id, day)
    month_start = windows.month_start(day)
    month_probably = (
        await probably_spending(
            db,
            user_id,
            date_from=month_start,
            date_to=_last_day(windows.month_end_exclusive(month_start)),
        )
    ).get(f"{day.year:04d}-{day.month:02d}", ProbablySpending(0, 0))
    available = money_on_hand - card_dues - bills_due - planned_total - settings.buffer_minor

    # After salary: the next window's declared Bills (an occurrence after payday) plus
    # its card bills, against the salary learned from the balance notices or told.
    declared_next = await _declared_bills_due(
        db, user_id, declared, day, window_end + timedelta(days=1), next_end
    )
    next_rows = _sorted_bills([*declared_next, *next_cards])
    next_due = _unpaid_total(next_rows)
    pay = await salary.current(db, user_id)
    if pay is not None and pay.seen_on > day:
        pay = None  # a backdated read never uses a salary first seen later
    # Paid a few days early (the last working day): it is already money on hand.
    landed = (
        pay is not None
        and not pay.stated
        and window_end - timedelta(days=salary.PAYDAY_WINDOW_DAYS) <= pay.seen_on <= day
    )
    after_salary = AfterSalaryResponse(
        window=WindowResponse(start=window_end, end=next_end),
        salary_minor=pay.amount_minor if pay else None,
        salary_seen_on=pay.seen_on if pay else None,
        salary_stated=pay.stated if pay else False,
        salary_landed=landed,
        bills=next_rows,
        bills_due_minor=next_due,
        available_minor=(
            available + (0 if landed else pay.amount_minor) - next_due if pay else None
        ),
    )
    return OverviewResponse(
        available_minor=available,
        currency=settings.currency,
        window=WindowResponse(start=day, end=window_end),
        components=OverviewComponents(
            money_on_hand_minor=money_on_hand,
            card_dues_minor=card_dues,
            bills_due_minor=bills_due,
            planned_task_costs_minor=planned_total,
            buffer_minor=settings.buffer_minor,
        ),
        accounts=[serialize_account(account) for account in accounts],
        bills=bill_rows,
        planned_tasks=planned_rows,
        month=MonthSpend(
            month=f"{day.year:04d}-{day.month:02d}",
            total_minor=month_total,
            one_off_minor=month_one_off,
            probably_spending_minor=month_probably.minor,
            probably_spending_count=month_probably.count,
        ),
        after_salary=after_salary,
    )


def _unpaid_total(rows: Sequence[BillDueResponse]) -> int:
    """What a list of Bills due sets aside: every row except a ``paid`` one."""
    return sum(row.amount_minor for row in rows if row.state != "paid")


def _sorted_bills(rows: Sequence[BillDueResponse]) -> list[BillDueResponse]:
    return sorted(rows, key=lambda row: (row.due_on, row.name.lower(), row.id))


async def _declared_bills_due(
    db: AsyncSession,
    user_id: str,
    bills: Sequence[FinanceBill],
    day: date,
    start: date,
    end: date,
) -> list[BillDueResponse]:
    """The declared Bills with an unpaid occurrence from ``start`` through ``end``.

    ``start == day`` is Available's window (an overdue one-off still counts); a later
    ``start`` is the window after payday, where only an occurrence on/after ``start``
    counts, so nothing already set aside before payday is set aside twice. A Bill whose
    cycle already has an attached payment (through ``day``) is paid and left out: the
    money left the account, so reserving it again would count it twice.
    """
    rows: list[BillDueResponse] = []
    for bill in bills:
        occurrence = windows.bill_occurrence_in_window(bill.due_on, bill.recurrence, start, end)
        if occurrence is None or (start > day and occurrence < start):
            continue
        if await bill_cycle_payment(db, user_id, bill, occurrence=occurrence, through=day):
            continue
        rows.append(
            BillDueResponse(
                id=bill.id,
                name=bill.name,
                amount_minor=bill.amount_minor,
                due_on=occurrence,
                recurrence=bill.recurrence,  # type: ignore[arg-type]
                is_active=bill.is_active,
            )
        )
    return rows


# --- Task budgets -------------------------------------------------------------


async def get_task_budget_row(
    db: AsyncSession, user_id: str, task_id: str
) -> FinanceTaskBudget | None:
    result = await db.execute(
        select(FinanceTaskBudget).where(
            FinanceTaskBudget.user_id == user_id, FinanceTaskBudget.task_id == task_id
        )
    )
    return result.scalar_one_or_none()


async def resolve_task(
    db: AsyncSession,
    user_id: str,
    *,
    task_id: str | None = None,
    task_title: str | None = None,
):
    """Resolve a task reference for Planned cost; raises a useful ValueError."""
    if task_id:
        task = await get_owned_task(db, user_id, task_id)
        if task is None:
            raise ValueError(f"Task '{task_id}' was not found.")
        return task
    if task_title:
        matches = await find_owned_tasks_by_title(db, user_id, task_title)
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise ValueError(f"No task titled '{task_title}' was found.")
        titles = ", ".join(f"'{match.title}'" for match in matches[:5])
        raise ValueError(f"More than one task matches '{task_title}'. Which one? {titles}")
    raise ValueError("Name a task by id or title.")


async def _linked_expenses(
    db: AsyncSession, user_id: str, task_id: str
) -> list[FinanceTransaction]:
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.task_id == task_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.direction.in_(_SPENDING_DIRECTIONS),
        )
        .order_by(FinanceTransaction.occurred_on.desc(), FinanceTransaction.created_at.desc())
    )
    return list(result.scalars().all())


def _actual_cost(expenses: list[FinanceTransaction]) -> int:
    return sum(_net_spend(row.direction, row.my_share_minor) for row in expenses)


async def task_budget_response(db: AsyncSession, user_id: str, task_id: str) -> TaskBudgetResponse:
    budget = await get_task_budget_row(db, user_id, task_id)
    expenses = await _linked_expenses(db, user_id, task_id)
    actual = _actual_cost(expenses)
    planned = budget.planned_minor if budget is not None else None
    return TaskBudgetResponse(
        task_id=task_id,
        planned_minor=planned,
        actual_minor=actual,
        variance_minor=(actual - planned) if planned is not None else None,
        planned_head_id=budget.planned_head_id if budget is not None else None,
        currency=budget.currency if budget is not None else DEFAULT_CURRENCY,
        linked_expenses=[
            LinkedExpense(
                id=row.id,
                occurred_on=row.occurred_on,
                merchant=row.merchant,
                my_share_minor=row.my_share_minor,
                direction=row.direction,  # type: ignore[arg-type]
                currency=row.currency,
            )
            for row in expenses
        ],
    )


async def set_task_budget(
    db: AsyncSession,
    user_id: str,
    *,
    task,
    planned_minor: int | None,
    planned_head_id: str | None = None,
) -> TaskBudgetResponse:
    """Set, replace or clear the Planned cost of an owned task."""
    if planned_minor is not None and int(planned_minor) < 0:
        raise ValueError("A Planned cost cannot be negative.")
    budget = await get_task_budget_row(db, user_id, task.id)
    if planned_minor is None:
        if budget is not None:
            await db.delete(budget)
            await db.flush()
            _effect()
        return await task_budget_response(db, user_id, task.id)
    if budget is None:
        budget = FinanceTaskBudget(
            user_id=user_id,
            task_id=task.id,
            planned_minor=int(planned_minor),
            planned_head_id=planned_head_id,
        )
        db.add(budget)
    else:
        budget.planned_minor = int(planned_minor)
        budget.planned_head_id = planned_head_id
    await db.flush()
    _effect()
    return await task_budget_response(db, user_id, task.id)
