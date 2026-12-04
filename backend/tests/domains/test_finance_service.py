"""Money domain service behaviour (#326).

The tests drive the service directly: the ledger semantics (My share is the unit
of record, refunds reduce spending, income/transfers never count), the itemised
Available arithmetic, trends, soft delete/restore, lazy Heads and task plans.
They never depend on the wall clock: every date is passed in or the clock seam is
frozen.
"""

from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.effects import begin_effects, drain_effects
from app.domains.finance import service
from app.domains.finance.models import (
    FinanceHead,
    FinanceSettings,
    FinanceTaskBudget,
    FinanceTransaction,
)
from app.domains.tasks.models import Task

AS_OF = date(2026, 10, 30)
WINDOW_END = date(2026, 11, 29)


def _freeze_clock(monkeypatch, day: date) -> None:
    async def fake_today(db, user_id):
        return day

    monkeypatch.setattr(service, "today", fake_today)


async def _account(db, user_id, *, kind="bank", balance=0, name="HDFC"):
    return await service.create_account(
        db, user_id, {"name": name, "kind": kind, "balance_minor": balance}
    )


async def _task(db, user_id, *, title="Rent", status="confirmed", scheduled=None, due=None):
    task = Task(
        user_id=user_id,
        title=title,
        status=status,
        scheduled_date=scheduled,
        due_date=due,
    )
    db.add(task)
    await db.flush()
    return task


async def _expense(db, user_id, **overrides):
    data = {
        "occurred_on": date(2026, 10, 5),
        "amount_minor": 100_000,
        "direction": "expense",
        "merchant": "HP Petrol",
    }
    data.update(overrides)
    # My share defaults to the total, exactly like the wire schema.
    data.setdefault("my_share_minor", data["amount_minor"])
    return await service.create_transaction(db, user_id, data)


# --- Available ----------------------------------------------------------------


async def test_available_itemises_every_component_and_explains_the_number(db, sample_user):
    user_id = sample_user.id
    await _account(db, user_id, balance=1_000_000, name="HDFC")
    await _account(db, user_id, balance=500_000, name="ICICI")
    await _account(db, user_id, kind="credit_card", balance=300_000, name="Infinia")

    await service.create_bill(
        db,
        user_id,
        {"name": "Electricity", "amount_minor": 100_000, "due_on": date(2026, 11, 5)},
    )
    # Overdue one-off still counts, and a monthly anchor rolls to its next
    # occurrence inside the window.
    await service.create_bill(
        db,
        user_id,
        {"name": "Insurance", "amount_minor": 50_000, "due_on": date(2026, 10, 1)},
    )
    await service.create_bill(
        db,
        user_id,
        {
            "name": "Broadband",
            "amount_minor": 40_000,
            "due_on": date(2026, 10, 5),
            "recurrence": "monthly",
        },
    )
    await service.create_bill(
        db,
        user_id,
        {"name": "December holiday", "amount_minor": 999_000, "due_on": date(2026, 12, 20)},
    )

    planned = await _task(db, user_id, title="Car servicing", scheduled=date(2026, 11, 2))
    await service.set_task_budget(db, user_id, task=planned, planned_minor=80_000)
    outside = await _task(db, user_id, title="Next year", scheduled=date(2026, 12, 15))
    await service.set_task_budget(db, user_id, task=outside, planned_minor=500_000)
    done = await _task(
        db, user_id, title="Already done", status="done", scheduled=date(2026, 11, 1)
    )
    await service.set_task_budget(db, user_id, task=done, planned_minor=10_000)
    undated = await _task(db, user_id, title="Someday")
    await service.set_task_budget(db, user_id, task=undated, planned_minor=7_000)

    overview = await service.get_overview(db, user_id, as_of=AS_OF)

    assert overview.window.start == AS_OF
    assert overview.window.end == WINDOW_END
    assert overview.components.money_on_hand_minor == 1_500_000
    # A card's balance is not its bill (#558): with no statement or statement mail,
    # no cycle is known, so the card counts no bill.
    assert overview.components.card_dues_minor == 0
    # Electricity + overdue Insurance + Broadband's next monthly occurrence.
    assert overview.components.bills_due_minor == 190_000
    # Only the open, dated task inside the window reserves money.
    assert overview.components.planned_task_costs_minor == 80_000
    assert overview.components.buffer_minor == 1_000_000
    assert overview.available_minor == 1_500_000 - 190_000 - 80_000 - 1_000_000

    assert [row.name for row in overview.bills] == [
        "Insurance",
        "Broadband",
        "Electricity",
    ]
    assert [row.title for row in overview.planned_tasks] == ["Car servicing"]
    assert overview.accounts[0].kind in ("bank", "credit_card")


async def test_settings_change_the_window_and_buffer(db, sample_user):
    user_id = sample_user.id
    await _account(db, user_id, balance=1_000_000)

    settings = await service.get_settings(db, user_id)
    assert settings.payday_day == 29
    assert settings.buffer_minor == 1_000_000
    # Reading settings must not create a row (the #297 concurrency lesson).
    count = await db.execute(select(func.count()).select_from(FinanceSettings))
    assert count.scalar_one() == 0

    settings = await service.update_settings(
        db, user_id, {"payday_day": 5, "buffer_minor": 200_000}
    )
    assert settings.payday_day == 5
    assert settings.buffer_minor == 200_000
    assert (await service.get_settings(db, user_id)).payday_day == 5

    overview = await service.get_overview(db, user_id, as_of=AS_OF)
    assert overview.window.end == date(2026, 11, 5)
    assert overview.available_minor == 1_000_000 - 200_000


def test_available_window_is_strictly_after_today():
    assert service.windows.next_payday(AS_OF, 29) == WINDOW_END


# --- Ledger semantics ---------------------------------------------------------


async def test_only_my_share_counts_and_refunds_reduce_spending(db, sample_user):
    user_id = sample_user.id
    await _account(db, user_id, balance=5_000_000)

    await _expense(
        db,
        user_id,
        amount_minor=600_000,
        my_share_minor=200_000,
        occurred_on=date(2026, 10, 3),
    )
    await _expense(
        db,
        user_id,
        direction="refund",
        amount_minor=50_000,
        my_share_minor=50_000,
        occurred_on=date(2026, 10, 4),
    )
    await _expense(
        db,
        user_id,
        direction="income",
        amount_minor=100_000,
        my_share_minor=100_000,
        occurred_on=date(2026, 10, 5),
    )
    await _expense(
        db,
        user_id,
        direction="transfer",
        amount_minor=70_000,
        my_share_minor=70_000,
        occurred_on=date(2026, 10, 6),
    )

    total, one_off = await service.month_spend(db, user_id, date(2026, 10, 15))

    assert total == 200_000 - 50_000
    assert one_off == 0


async def test_one_off_spend_is_tracked_separately(db, sample_user):
    user_id = sample_user.id
    await _expense(db, user_id, amount_minor=200_000, one_off=False)
    await _expense(db, user_id, amount_minor=300_000, my_share_minor=100_000, one_off=True)

    total, one_off = await service.month_spend(db, user_id, date(2026, 10, 15))

    assert total == 300_000
    assert one_off == 100_000  # only the flagged expense is one-off


async def test_my_share_must_be_between_zero_and_the_total(db, sample_user):
    user_id = sample_user.id

    with pytest.raises(ValueError, match="My share"):
        await _expense(db, user_id, amount_minor=100_000, my_share_minor=200_000)
    with pytest.raises(ValueError, match="negative"):
        await _expense(db, user_id, amount_minor=-1)


async def test_external_reference_is_idempotent_per_source(db, sample_user):
    user_id = sample_user.id
    await _expense(db, user_id, source="gmail", external_ref="msg-1")

    with pytest.raises(ValueError, match="already recorded"):
        await _expense(db, user_id, source="gmail", external_ref="msg-1")

    # A manual row is unaffected: only capture sources carry external refs.
    await _expense(db, user_id, source="manual", external_ref="msg-1")


async def test_soft_delete_removes_from_every_read_and_restore_returns_it(db, sample_user):
    user_id = sample_user.id
    transaction = await _expense(db, user_id, amount_minor=200_000)

    assert len(await service.list_transactions(db, user_id)) == 1
    assert await service.month_spend(db, user_id, date(2026, 10, 15)) == (200_000, 0)

    await service.soft_delete_transaction(db, transaction)

    assert await service.list_transactions(db, user_id) == []
    assert await service.get_transaction(db, user_id, transaction.id) is None
    assert (
        await service.get_transaction(db, user_id, transaction.id, include_deleted=True) is not None
    )
    assert await service.month_spend(db, user_id, date(2026, 10, 15)) == (0, 0)

    await service.restore_transaction(db, transaction)

    assert len(await service.list_transactions(db, user_id)) == 1
    assert await service.month_spend(db, user_id, date(2026, 10, 15)) == (200_000, 0)


async def test_writes_emit_the_finance_effect(db, sample_user):
    begin_effects()
    await _expense(db, sample_user.id)

    assert "finance" in drain_effects()


# --- Heads --------------------------------------------------------------------


async def test_heads_seed_lazily_once_and_resolve_by_name(db, sample_user):
    user_id = sample_user.id

    heads = await service.list_heads(db, user_id)
    assert [head.name for head in heads] == [
        "Fuel",
        "Groceries",
        "Dining",
        "Travel",
        "Shopping",
        "Bills",
        "Rent",
        "Subscriptions",
        "Car",
        "Health",
        "Entertainment",
        "Home",
        "Gifts",
        "Education",
        "Personal care",
    ]
    # A second read does not seed a second set.
    assert len(await service.list_heads(db, user_id)) == 15

    transaction = await _expense(db, user_id, head="Taxes")
    head = await service.get_head(db, user_id, transaction.head_id)
    assert head is not None and head.name == "Taxes"

    with pytest.raises(ValueError, match="already exists"):
        await service.create_head(db, user_id, "fuel")

    renamed = await service.update_head(db, user_id, heads[0], {"name": "Petrol"})
    assert renamed.name == "Petrol"


# --- Trends -------------------------------------------------------------------


async def test_trends_bucket_months_and_split_by_head(db, sample_user, monkeypatch):
    _freeze_clock(monkeypatch, AS_OF)
    user_id = sample_user.id
    fuel = await service.resolve_head(db, user_id, name="Fuel")
    groceries = await service.resolve_head(db, user_id, name="Groceries")

    await _expense(db, user_id, occurred_on=date(2026, 8, 12), amount_minor=50_000)
    await _expense(
        db,
        user_id,
        occurred_on=date(2026, 9, 12),
        amount_minor=100_000,
        my_share_minor=100_000,
        one_off=True,
    )
    await _expense(db, user_id, occurred_on=date(2026, 10, 2), amount_minor=60_000, head_id=fuel.id)
    await _expense(
        db,
        user_id,
        occurred_on=date(2026, 10, 9),
        amount_minor=40_000,
        head_id=groceries.id,
    )
    await _expense(db, user_id, occurred_on=date(2026, 10, 10), amount_minor=30_000)
    await _expense(
        db,
        user_id,
        occurred_on=date(2026, 10, 15),
        amount_minor=25_000,
        head_id=fuel.id,
        one_off=True,
    )

    result = await service.trends(db, user_id, months=3)

    assert [row.month for row in result.total] == ["2026-08", "2026-09", "2026-10"]
    assert [row.total_minor for row in result.total] == [50_000, 100_000, 155_000]
    assert [row.one_off_minor for row in result.total] == [0, 100_000, 25_000]
    # By-Head carries its own one-off split so the All / Regular / One-off filter
    # can move the list with the series (#328). Descending by total.
    assert [row.name for row in result.by_head] == ["Fuel", "Groceries", "Not sorted yet"]
    by_head = {row.name: row for row in result.by_head}
    assert by_head["Fuel"].total_minor == 85_000
    assert by_head["Fuel"].one_off_minor == 25_000
    assert by_head["Groceries"].total_minor == 40_000
    assert by_head["Groceries"].one_off_minor == 0
    assert by_head["Not sorted yet"].total_minor == 30_000
    assert by_head["Not sorted yet"].one_off_minor == 0
    assert result.current_month_total_minor == 155_000
    assert result.current_month_one_off_minor == 25_000


async def test_list_transactions_filters(db, sample_user):
    user_id = sample_user.id
    fuel = await service.resolve_head(db, user_id, name="Fuel")
    await _expense(db, user_id, head_id=fuel.id, merchant="HP Petrol", one_off=False)
    await _expense(db, user_id, head_id=fuel.id, merchant="Shell", one_off=True)
    await _expense(db, user_id, merchant="BigBasket", occurred_on=date(2026, 9, 1))

    one_off = await service.list_transactions(db, user_id, one_off=True)
    assert [row.merchant for row in one_off] == ["Shell"]

    searched = await service.list_transactions(db, user_id, query="basket")
    assert [row.merchant for row in searched] == ["BigBasket"]

    october = await service.list_transactions(
        db, user_id, date_from=date(2026, 10, 1), date_to=date(2026, 10, 31)
    )
    assert len(october) == 2

    by_head = await service.transaction_list_response(db, user_id, head_id=fuel.id)
    assert by_head.count == 2
    assert by_head.total_minor == 200_000


# --- Task budgets -------------------------------------------------------------


async def test_task_planned_vs_actual_and_clear(db, sample_user):
    user_id = sample_user.id
    task = await _task(db, user_id, title="Car servicing", scheduled=date(2026, 11, 2))

    budget = await service.set_task_budget(db, user_id, task=task, planned_minor=200_000)
    assert budget.planned_minor == 200_000
    assert budget.actual_minor == 0
    assert budget.variance_minor == -200_000

    await _expense(db, user_id, amount_minor=300_000, my_share_minor=300_000, task_id=task.id)
    await _expense(
        db,
        user_id,
        direction="refund",
        amount_minor=20_000,
        my_share_minor=20_000,
        task_id=task.id,
    )

    read = await service.task_budget_response(db, user_id, task.id)
    assert read.actual_minor == 280_000
    assert read.variance_minor == 80_000
    assert read.currency == "INR"
    assert len(read.linked_expenses) == 2
    assert all(expense.currency == "INR" for expense in read.linked_expenses)

    cleared = await service.set_task_budget(db, user_id, task=task, planned_minor=None)
    assert cleared.planned_minor is None
    assert cleared.actual_minor == 280_000
    assert cleared.variance_minor is None

    rows = await db.execute(select(func.count()).select_from(FinanceTaskBudget))
    assert rows.scalar_one() == 0


async def test_resolve_task_by_id_or_title(db, sample_user):
    user_id = sample_user.id
    task = await _task(db, user_id, title="Electrician", scheduled=date(2026, 11, 4))

    assert (await service.resolve_task(db, user_id, task_id=task.id)).id == task.id
    assert (await service.resolve_task(db, user_id, task_title="electrician")).id == task.id
    with pytest.raises(ValueError, match="No task"):
        await service.resolve_task(db, user_id, task_title="Nothing")

    await _task(db, user_id, title="Electrician", scheduled=date(2026, 11, 5))
    with pytest.raises(ValueError, match="More than one"):
        await service.resolve_task(db, user_id, task_title="Electrician")


async def test_linking_an_expense_to_a_missing_task_is_rejected(db, sample_user):
    with pytest.raises(ValueError, match="Task"):
        await _expense(db, sample_user.id, task_id="does-not-exist")


async def test_soft_deleted_expense_stays_in_finance_history(db, sample_user):
    """The tasks domain purges tasks; the linked expense must survive it."""
    user_id = sample_user.id
    task = await _task(db, user_id, title="Car servicing", scheduled=date(2026, 11, 2))
    transaction = await _expense(db, user_id, task_id=task.id)
    await service.soft_delete_transaction(db, transaction)

    # The task itself may be hard-purged by the tasks retention job; finance's
    # detached task_id means the expense row is untouched.
    await db.delete(task)
    await db.flush()

    stored = await db.get(FinanceTransaction, transaction.id)
    assert stored is not None
    assert stored.task_id is not None


# --- Review remediation regressions (#326) -----------------------------------


async def test_update_transaction_preserves_my_share_when_amounts_are_untouched(db, sample_user):
    user_id = sample_user.id
    transaction = await _expense(db, user_id, amount_minor=600_000, my_share_minor=200_000)

    updated = await service.update_transaction(db, user_id, transaction, {"merchant": "Shell"})

    assert updated.amount_minor == 600_000
    assert updated.my_share_minor == 200_000
    assert await service.month_spend(db, user_id, date(2026, 10, 15)) == (200_000, 0)

    # A head-only correction must preserve the split too.
    fuel = await service.resolve_head(db, user_id, name="Fuel")
    updated = await service.update_transaction(db, user_id, updated, {"head_id": fuel.id})
    assert updated.my_share_minor == 200_000


async def test_update_transaction_amount_only_clamps_my_share(db, sample_user):
    user_id = sample_user.id
    transaction = await _expense(db, user_id, amount_minor=600_000, my_share_minor=500_000)

    updated = await service.update_transaction(db, user_id, transaction, {"amount_minor": 300_000})

    assert updated.amount_minor == 300_000
    assert updated.my_share_minor == 300_000


async def test_list_totals_span_the_whole_filter_not_just_the_page(db, sample_user):
    user_id = sample_user.id
    for amount in (100_000, 200_000, 300_000):
        await _expense(db, user_id, amount_minor=amount, merchant=f"M{amount}")

    response = await service.transaction_list_response(db, user_id, limit=2)

    assert response.count == 2  # this page
    assert response.total_count == 3  # the whole filter
    assert response.total_minor == 600_000
    assert len(response.transactions) == 2


async def test_create_transaction_seeds_the_default_heads_on_first_write(db, sample_user):
    # A fresh owner with no page read: the Expense write itself must perform the
    # seed, so the ledger never starts headless even if no read happened first.
    from app.core.models import User

    fresh = User(email="fresh-money@e.com", password_hash="x", name="Fresh")
    db.add(fresh)
    await db.flush()
    before = await db.scalar(
        select(func.count()).select_from(FinanceHead).where(FinanceHead.user_id == fresh.id)
    )
    assert before == 0

    await _expense(db, fresh.id, amount_minor=240_000)
    heads = await service.list_heads(db, fresh.id, seed=False)

    assert [head.name for head in heads] == list(service.DEFAULT_HEADS)
    assert [head.id for head in heads] == [
        service.default_head_id(fresh.id, name) for name in service.DEFAULT_HEADS
    ]
    count = await db.scalar(
        select(func.count()).select_from(FinanceHead).where(FinanceHead.user_id == fresh.id)
    )
    assert count == len(service.DEFAULT_HEADS)


async def test_archiving_every_head_does_not_reseed_or_raise(db, sample_user):
    user_id = sample_user.id
    heads = await service.list_heads(db, user_id)
    assert len(heads) == len(service.DEFAULT_HEADS)
    for head in heads:
        await service.update_head(db, user_id, head, {"is_archived": True})

    active = await service.ensure_default_heads(db, user_id)

    assert active == []
    rows = await db.scalar(
        select(func.count()).select_from(FinanceHead).where(FinanceHead.user_id == user_id)
    )
    assert rows == len(service.DEFAULT_HEADS)
    assert await service.list_heads(db, user_id) == []


async def test_negative_bill_and_planned_cost_are_rejected(db, sample_user):
    user_id = sample_user.id
    with pytest.raises(ValueError, match="negative"):
        await service.create_bill(
            db,
            user_id,
            {"name": "Bad", "amount_minor": -1, "due_on": date(2026, 11, 1)},
        )

    task = await _task(db, user_id, title="Car servicing", scheduled=date(2026, 11, 2))
    with pytest.raises(ValueError, match="negative"):
        await service.set_task_budget(db, user_id, task=task, planned_minor=-500)


async def test_account_and_bill_updates_reject_explicit_nulls(db, sample_user):
    user_id = sample_user.id
    account = await _account(db, user_id)
    with pytest.raises(ValueError, match="cannot be blank"):
        await service.update_account(db, user_id, account, {"name": None})
    with pytest.raises(ValueError, match="cannot be blank"):
        await service.update_account(db, user_id, account, {"balance_minor": None})
    with pytest.raises(ValueError, match="needs a name"):
        await service.update_account(db, user_id, account, {"name": "   "})

    bill = await service.create_bill(
        db,
        user_id,
        {"name": "Netflix", "amount_minor": 64900, "due_on": date(2026, 11, 3)},
    )
    with pytest.raises(ValueError, match="cannot be blank"):
        await service.update_bill(db, user_id, bill, {"name": None})
    with pytest.raises(ValueError, match="cannot be blank"):
        await service.update_bill(db, user_id, bill, {"is_active": None})
    assert bill.name == "Netflix"


async def test_duplicate_external_ref_cannot_leave_a_partial_head(db, sample_user):
    user_id = sample_user.id
    first = await _expense(db, user_id, source="gmail", external_ref="m-1")
    heads_before = {head.name for head in await service.list_heads(db, user_id, seed=False)}

    with pytest.raises(ValueError, match="already recorded"):
        await service.create_transaction(
            db,
            user_id,
            {
                "occurred_on": date(2026, 10, 5),
                "amount_minor": 100_000,
                "source": "gmail",
                "external_ref": "m-1",
                "head": "Should Not Exist",
            },
        )

    heads_after = {head.name for head in await service.list_heads(db, user_id, seed=False)}
    assert "Should Not Exist" not in heads_after
    assert heads_after == heads_before
    assert first.external_ref == "m-1"


def test_open_task_statuses_are_one_canonical_tuple():
    from app.core.cross_domain_reads import OPEN_TASK_STATUSES

    assert OPEN_TASK_STATUSES == ("pending_review", "confirmed", "scheduled", "in_progress")
    assert set(OPEN_TASK_STATUSES).isdisjoint({"done", "skipped"})


async def test_a_purged_task_does_not_break_an_unrelated_expense_patch(db, sample_user):
    user_id = sample_user.id
    task = await _task(db, user_id, title="Car servicing", scheduled=date(2026, 11, 2))
    transaction = await _expense(db, user_id, task_id=task.id)

    # The tasks domain purges rows after 30 days; the detached task_id stays.
    await db.delete(task)
    await db.flush()

    updated = await service.update_transaction(db, user_id, transaction, {"merchant": "Shell"})

    assert updated.merchant == "Shell"
    assert updated.task_id == task.id  # historical link preserved, not validated


async def test_explicit_null_on_non_nullable_transaction_fields_is_rejected(db, sample_user):
    user_id = sample_user.id
    transaction = await _expense(db, user_id, amount_minor=600_000, my_share_minor=200_000)

    for patch in ({"amount_minor": None}, {"my_share_minor": None}, {"direction": None}):
        with pytest.raises(ValueError, match="cannot be blank"):
            await service.update_transaction(db, user_id, transaction, patch)


async def test_archived_explicit_null_and_concurrent_seed_are_safe(db, sample_user):
    user_id = sample_user.id
    await _account(db, user_id, balance=100)
    account = (await service.list_accounts(db, user_id))[0]
    with pytest.raises(ValueError, match="cannot be blank"):
        await service.update_account(db, user_id, account, {"is_archived": None})

    # Simulate the other writer of a concurrent first seed: one deterministic row
    # already exists, so ensure must return it rather than inserting duplicates.
    seed = FinanceHead(
        id=service.default_head_id(user_id, service.DEFAULT_HEADS[0]),
        user_id=user_id,
        name=service.DEFAULT_HEADS[0],
        sort_order=0,
    )
    db.add(seed)
    await db.flush()

    heads = await service.ensure_default_heads(db, user_id)

    assert [head.id for head in heads] == [seed.id]
    count = await db.scalar(
        select(func.count()).select_from(FinanceHead).where(FinanceHead.user_id == user_id)
    )
    assert count == 1


LEGACY_EIGHT = (
    "Fuel",
    "Groceries",
    "Dining",
    "Rent",
    "Utilities",
    "Shopping",
    "Subscriptions",
    "Car service",
)


async def _seed_legacy_heads(db, user_id, names=LEGACY_EIGHT, *, deterministic=True):
    for index, name in enumerate(names):
        head_id = service.default_head_id(user_id, name) if deterministic else None
        db.add(FinanceHead(id=head_id, user_id=user_id, name=name, sort_order=index))
    await db.flush()


async def test_untouched_legacy_default_heads_upgrade_to_the_current_defaults(db, sample_user):
    """An owner seeded by the old eight-Head default (and nothing else) gets the new list."""
    user_id = sample_user.id
    await _seed_legacy_heads(db, user_id)

    heads = await service.ensure_default_heads(db, user_id)

    assert [head.name for head in heads] == list(service.DEFAULT_HEADS)
    names = set(await db.scalars(select(FinanceHead.name).where(FinanceHead.user_id == user_id)))
    assert "Utilities" not in names and "Car service" not in names


async def test_legacy_heads_in_use_are_never_replaced(db, sample_user):
    user_id = sample_user.id
    await _seed_legacy_heads(db, user_id)
    # A row booked under the old defaults (inserted directly: going through
    # create_transaction would seed first, which is the upgrade under test).
    utilities_id = service.default_head_id(user_id, "Utilities")
    db.add(
        FinanceTransaction(
            user_id=user_id,
            occurred_on=date(2026, 10, 5),
            amount_minor=100_000,
            my_share_minor=100_000,
            direction="expense",
            head_id=utilities_id,
        )
    )
    await db.flush()

    heads = await service.ensure_default_heads(db, user_id)

    assert [head.name for head in heads] == list(LEGACY_EIGHT)


async def test_owner_made_or_renamed_heads_are_never_replaced(db, sample_user):
    user_id = sample_user.id
    # Same names, but not the deterministic seed ids: the owner made these.
    await _seed_legacy_heads(db, user_id, deterministic=False)
    assert [h.name for h in await service.ensure_default_heads(db, user_id)] == list(LEGACY_EIGHT)


async def test_a_partial_or_extended_legacy_set_is_left_alone(db, sample_user):
    user_id = sample_user.id
    await _seed_legacy_heads(db, user_id, names=LEGACY_EIGHT[:7])
    heads = await service.ensure_default_heads(db, user_id)
    assert [head.name for head in heads] == list(LEGACY_EIGHT[:7])
