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
from datetime import UTC, date, datetime

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.cross_domain_reads import (
    find_owned_tasks_by_title,
    get_owned_task,
    open_tasks_dated_through,
)
from app.core.effects import EffectResource, write_effect
from app.core.time import today
from app.domains.finance import windows
from app.domains.finance.models import (
    DEFAULT_BUFFER_MINOR,
    DEFAULT_CURRENCY,
    DEFAULT_HEADS,
    DEFAULT_PAYDAY_DAY,
    FinanceAccount,
    FinanceBill,
    FinanceHead,
    FinanceSettings,
    FinanceTaskBudget,
    FinanceTransaction,
)
from app.domains.finance.schemas import (
    BillDueResponse,
    BillResponse,
    LinkedExpense,
    MonthSpend,
    OverviewComponents,
    OverviewResponse,
    PlannedTaskResponse,
    TaskBudgetResponse,
    TransactionListResponse,
    TransactionResponse,
    TrendHead,
    TrendMonth,
    TrendsResponse,
    WindowResponse,
    serialize_account,
    serialize_bill,
    serialize_transaction,
)

logger = logging.getLogger(__name__)

_SPENDING_DIRECTIONS = ("expense", "refund")
_TRANSACTION_NON_NULLABLE = (
    "amount_minor",
    "my_share_minor",
    "direction",
    "one_off",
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
    )
    db.add(account)
    await db.flush()
    _effect()
    return account


_ACCOUNT_NON_NULLABLE = ("name", "kind", "balance_minor", "is_archived")


async def update_account(
    db: AsyncSession, user_id: str, account: FinanceAccount, data: dict
) -> FinanceAccount:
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
    await db.flush()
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


async def ensure_default_heads(db: AsyncSession, user_id: str) -> list[FinanceHead]:
    """Seed the starting Heads once per owner; never re-seed.

    Seeding is a lazy write on the first Money read *and* the first Expense
    write. Once any Head row exists — including an archived one — the defaults
    are never inserted again, so archiving every Head cannot collide with the
    unique constraint. The insert is an idempotent upsert keyed by
    ``(user_id, name)``, so two concurrent first uses cannot 500; a read path
    must not commit, and deterministic ids keep a rolled-back seed harmless.
    """
    existing = await db.execute(
        select(FinanceHead.id).where(FinanceHead.user_id == user_id).limit(1)
    )
    if existing.scalar_one_or_none() is not None:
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
    await db.flush()
    await db.refresh(settings)
    _effect()
    return settings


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
    return [
        serialize_bill(
            bill,
            today=day,
            next_due_on=windows.bill_next_due(bill.due_on, bill.recurrence, day),
        )
        for bill in bills
    ]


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


async def create_bill(db: AsyncSession, user_id: str, data: dict) -> FinanceBill:
    if int(data["amount_minor"]) < 0:
        raise ValueError("A Bill amount cannot be negative.")
    head_id, account_id = await _validate_bill_links(db, user_id, data)
    bill = FinanceBill(
        user_id=user_id,
        name=_clean_name(data["name"]),
        amount_minor=int(data["amount_minor"]),
        due_on=data["due_on"],
        recurrence=data.get("recurrence") or "none",
        is_active=bool(data.get("is_active", True)),
        head_id=head_id,
        account_id=account_id,
        currency=data.get("currency") or "INR",
    )
    db.add(bill)
    await db.flush()
    _effect()
    return bill


_BILL_NON_NULLABLE = ("name", "amount_minor", "due_on", "recurrence", "is_active")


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
    ):
        if field not in data:
            continue
        value = data[field]
        if field == "name":
            value = _clean_name(value)
            if not value:
                raise ValueError("A Bill needs a name.")
        setattr(bill, field, value)
    await db.flush()
    await db.refresh(bill)
    _effect()
    return bill


async def delete_bill(db: AsyncSession, bill: FinanceBill) -> None:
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
    if direction not in ("expense", "refund"):
        # Income and transfers are recorded so balances/reconciliations can use
        # them later, but they are never split: My share is the whole amount.
        share = amount_minor
    return share


def _transaction_conditions(
    user_id: str,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    head_id: str | None = None,
    account_id: str | None = None,
    one_off: bool | None = None,
    direction: str | None = None,
    status: str | None = None,
    task_id: str | None = None,
    query: str | None = None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [
        FinanceTransaction.user_id == user_id,
        FinanceTransaction.deleted_at.is_(None),
    ]
    if date_from is not None:
        conditions.append(FinanceTransaction.occurred_on >= date_from)
    if date_to is not None:
        conditions.append(FinanceTransaction.occurred_on <= date_to)
    if head_id is not None:
        conditions.append(FinanceTransaction.head_id == head_id)
    if account_id is not None:
        conditions.append(FinanceTransaction.account_id == account_id)
    if one_off is not None:
        conditions.append(FinanceTransaction.one_off.is_(one_off))
    if direction is not None:
        conditions.append(FinanceTransaction.direction == direction)
    if status is not None:
        conditions.append(FinanceTransaction.status == status)
    if task_id is not None:
        conditions.append(FinanceTransaction.task_id == task_id)
    if query:
        needle = f"%{query.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(func.coalesce(FinanceTransaction.merchant, "")).like(needle),
                func.lower(func.coalesce(FinanceTransaction.note, "")).like(needle),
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
    direction: str | None = None,
    status: str | None = None,
    task_id: str | None = None,
    query: str | None = None,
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
    )
    statement = (
        select(FinanceTransaction)
        .where(*conditions)
        .order_by(
            FinanceTransaction.occurred_on.desc(),
            FinanceTransaction.created_at.desc(),
            FinanceTransaction.id,
        )
        .limit(min(max(limit, 0), 500))
        .offset(max(offset, 0))
    )
    result = await db.execute(statement)
    return list(result.scalars().all())


async def transaction_summary(db: AsyncSession, user_id: str, **filters) -> tuple[int, int]:
    """``(matching rows, net spend)`` over the **whole filter**, not one page."""
    filters.pop("limit", None)
    filters.pop("offset", None)
    conditions = _transaction_conditions(user_id, **filters)
    count = await db.scalar(select(func.count()).select_from(FinanceTransaction).where(*conditions))
    total = await db.scalar(
        select(func.coalesce(func.sum(_spend_expression()), 0)).where(*conditions)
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


async def serialize_transactions(
    db: AsyncSession, user_id: str, transactions: list[FinanceTransaction]
) -> list[TransactionResponse]:
    heads, accounts = await _transaction_names(db, user_id, transactions)
    return [
        serialize_transaction(
            row,
            head_name=heads.get(row.head_id) if row.head_id else None,
            account_name=accounts.get(row.account_id) if row.account_id else None,
        )
        for row in transactions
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
    head, account_id, task_id = await _validate_transaction_links(db, user_id, data)
    transaction = FinanceTransaction(
        user_id=user_id,
        occurred_on=day,
        amount_minor=amount_minor,
        my_share_minor=my_share_minor,
        currency=data.get("currency") or "INR",
        direction=direction,
        one_off=bool(data.get("one_off", False)),
        head_id=head.id if head is not None else None,
        account_id=account_id,
        merchant=_clean_name(data.get("merchant")) or None,
        note=_clean_name(data.get("note")) or None,
        task_id=task_id,
        source=source,
        status=data.get("status") or "posted",
        external_ref=data.get("external_ref"),
    )
    db.add(transaction)
    await db.flush()
    _effect()
    return transaction


async def update_transaction(
    db: AsyncSession, user_id: str, transaction: FinanceTransaction, data: dict
) -> FinanceTransaction:
    """Correct an Expense, preserving everything the caller did not mention.

    My share is only re-derived when the total or the share is actually in the
    payload: a head/merchant/date/flag-only correction must never silently reset
    a split back to the full amount. Every reference and the idempotency key are
    validated before the row (or a Head) is mutated, so a rejected update leaves
    no partial write behind.
    """
    # --- validate everything first -----------------------------------------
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

    account_id = data.get("account_id", transaction.account_id)
    if account_id is not None and await get_account(db, user_id, account_id) is None:
        raise ValueError(f"Account '{account_id}' was not found.")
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
    if data.get("status") is not None:
        transaction.status = data["status"]
    if data.get("one_off") is not None:
        transaction.one_off = bool(data["one_off"])
    if "merchant" in data:
        transaction.merchant = _clean_name(data["merchant"]) or None
    if "note" in data:
        transaction.note = _clean_name(data["note"]) or None
    if "external_ref" in data:
        transaction.external_ref = data.get("external_ref")
    transaction.amount_minor = amount_minor
    transaction.my_share_minor = share
    await db.flush()
    await db.refresh(transaction)
    _effect()
    return transaction


async def soft_delete_transaction(
    db: AsyncSession, transaction: FinanceTransaction
) -> FinanceTransaction:
    transaction.deleted_at = _utcnow()
    await db.flush()
    await db.refresh(transaction)
    _effect()
    return transaction


async def restore_transaction(
    db: AsyncSession, transaction: FinanceTransaction
) -> FinanceTransaction:
    transaction.deleted_at = None
    await db.flush()
    await db.refresh(transaction)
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
            FinanceTransaction.occurred_on >= start,
            FinanceTransaction.occurred_on < end,
        )
    )
    rows = list(result.scalars().all())
    total = sum(_net_spend(row.direction, row.my_share_minor) for row in rows)
    one_off = sum(_net_spend(row.direction, row.my_share_minor) for row in rows if row.one_off)
    return total, one_off


async def spending_by_head(
    db: AsyncSession, user_id: str, day: date
) -> tuple[int, list[TrendHead]]:
    """The month's net spending grouped by Head, plus a "Not sorted yet" row."""
    start = windows.month_start(day)
    end = windows.month_end_exclusive(day)
    result = await db.execute(
        select(
            FinanceTransaction.head_id,
            FinanceTransaction.direction,
            FinanceTransaction.my_share_minor,
            FinanceTransaction.one_off,
        ).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.direction.in_(_SPENDING_DIRECTIONS),
            FinanceTransaction.occurred_on >= start,
            FinanceTransaction.occurred_on < end,
        )
    )
    totals: dict[str | None, int] = {}
    one_offs: dict[str | None, int] = {}
    for head_id, direction, my_share_minor, one_off in result.all():
        amount = _net_spend(direction, my_share_minor)
        totals[head_id] = totals.get(head_id, 0) + amount
        if one_off:
            one_offs[head_id] = one_offs.get(head_id, 0) + amount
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
        )
        for head_id, total in totals.items()
    ]
    rows.sort(key=lambda row: (-row.total_minor, row.name.lower()))
    total = sum(row.total_minor for row in rows)
    return total, rows


async def trends(
    db: AsyncSession, user_id: str, *, months: int = 6, as_of: date | None = None
) -> TrendsResponse:
    day = as_of or await today(db, user_id)
    starts = windows.recent_month_starts(day, months)
    range_start = starts[0]
    range_end = windows.month_end_exclusive(starts[-1])
    result = await db.execute(
        select(
            FinanceTransaction.occurred_on,
            FinanceTransaction.direction,
            FinanceTransaction.my_share_minor,
            FinanceTransaction.one_off,
        ).where(
            FinanceTransaction.user_id == user_id,
            FinanceTransaction.deleted_at.is_(None),
            FinanceTransaction.direction.in_(_SPENDING_DIRECTIONS),
            FinanceTransaction.occurred_on >= range_start,
            FinanceTransaction.occurred_on < range_end,
        )
    )
    buckets: dict[str, dict[str, int]] = {
        f"{start.year:04d}-{start.month:02d}": {"total": 0, "one_off": 0} for start in starts
    }
    for occurred_on, direction, my_share_minor, one_off in result.all():
        key = f"{occurred_on.year:04d}-{occurred_on.month:02d}"
        bucket = buckets.get(key)
        if bucket is None:
            continue
        amount = _net_spend(direction, my_share_minor)
        bucket["total"] += amount
        if one_off:
            bucket["one_off"] += amount
    current_key = f"{day.year:04d}-{day.month:02d}"
    _, by_head = await spending_by_head(db, user_id, day)
    current = buckets.get(current_key, {"total": 0, "one_off": 0})
    return TrendsResponse(
        total=[
            TrendMonth(
                month=key,
                total_minor=buckets[key]["total"],
                one_off_minor=buckets[key]["one_off"],
            )
            for key in buckets
        ],
        by_head=by_head,
        current_month_total_minor=current["total"],
        current_month_one_off_minor=current["one_off"],
    )


# --- Available ----------------------------------------------------------------


async def get_overview(
    db: AsyncSession, user_id: str, *, as_of: date | None = None
) -> OverviewResponse:
    """The one itemised Available read: every component plus its explaining rows."""
    settings = await get_settings(db, user_id)
    day = as_of or await today(db, user_id)
    window_end = windows.next_payday(day, settings.payday_day)
    accounts = await list_accounts(db, user_id)
    money_on_hand = sum(account.balance_minor for account in accounts if account.kind == "bank")
    card_dues = sum(account.balance_minor for account in accounts if account.kind == "credit_card")

    bills_due = 0
    bill_rows: list[BillDueResponse] = []
    for bill in await list_bills(db, user_id):
        occurrence = windows.bill_occurrence_in_window(
            bill.due_on, bill.recurrence, day, window_end
        )
        if occurrence is None:
            continue
        bills_due += bill.amount_minor
        bill_rows.append(
            BillDueResponse(
                id=bill.id,
                name=bill.name,
                amount_minor=bill.amount_minor,
                due_on=occurrence,
                recurrence=bill.recurrence,  # type: ignore[arg-type]
                is_active=bill.is_active,
            )
        )
    bill_rows.sort(key=lambda row: (row.due_on, row.name.lower()))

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
    available = money_on_hand - card_dues - bills_due - planned_total - settings.buffer_minor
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
        ),
    )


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
