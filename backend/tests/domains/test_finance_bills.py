"""Bills grow up (#519): yearly Bills in Available, payee auto-attach, suggestions.

Everything drives the service with the local day passed in (``as_of``); no wall
clock. The attach rule: a Bill with a payee key reserves money for Available only
inside the payday window and only until its current cycle has a posted Expense
whose payee matches; "attached" is derived on every read, never stored.
"""

from datetime import date

import pytest

from app.core.models import User
from app.domains.finance import service

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
TODAY = date(2026, 11, 19)  # payday 29: the window is 19 Nov -> 29 Nov


async def _bank(db, user_id, balance=1_000_000):
    await service.update_settings(db, user_id, {"buffer_minor": 0})
    return await service.create_account(
        db, user_id, {"name": "HDFC", "kind": "bank", "balance_minor": balance}
    )


async def _bill(db, user_id, **overrides):
    data = {
        "name": "Netflix",
        "amount_minor": 49_900,
        "due_on": date(2026, 11, 25),
        "recurrence": "monthly",
    }
    data.update(overrides)
    return await service.create_bill(db, user_id, data)


async def _pay(db, user_id, on: date, *, merchant="Netflix", minor=49_900, **overrides):
    data = {
        "occurred_on": on,
        "amount_minor": minor,
        "my_share_minor": minor,
        "direction": "expense",
        "merchant": merchant,
    }
    data.update(overrides)
    return await service.create_transaction(db, user_id, data)


async def _bills_due(db, user_id) -> int:
    overview = await service.get_overview(db, user_id, as_of=TODAY)
    return overview.components.bills_due_minor


# --- Yearly Bills in Available ------------------------------------------------


async def test_a_yearly_bill_reserves_money_only_in_the_window_its_anniversary_falls_in(
    db, sample_user
):
    user_id = sample_user.id
    await _bank(db, user_id)
    await _bill(
        db,
        user_id,
        name="Prime",
        amount_minor=149_900,
        due_on=date(2025, 11, 27),
        recurrence="yearly",
    )

    overview = await service.get_overview(db, user_id, as_of=TODAY)
    assert overview.components.bills_due_minor == 149_900
    assert [(row.name, row.due_on) for row in overview.bills] == [("Prime", date(2026, 11, 27))]
    assert overview.available_minor == 1_000_000 - 149_900

    # The same Bill a month earlier: its anniversary is past the window.
    earlier = await service.get_overview(db, user_id, as_of=date(2026, 10, 20))
    assert earlier.components.bills_due_minor == 0


async def test_a_yearly_bill_that_already_passed_this_year_reserves_nothing_until_next_year(
    db, sample_user
):
    user_id = sample_user.id
    await _bank(db, user_id)
    await _bill(db, user_id, name="Insurance", due_on=date(2026, 3, 2), recurrence="yearly")

    assert await _bills_due(db, user_id) == 0
    bills = await service.list_bill_responses(db, user_id)
    assert bills[0].next_due_on == date(2027, 3, 2)


# --- The attached-payment rule ------------------------------------------------


async def test_a_keyed_bill_stops_reserving_once_its_cycle_has_a_payment(db, sample_user):
    user_id = sample_user.id
    await _bank(db, user_id)
    created = await _bill(db, user_id, payee_match_key="netflix")
    assert await _bills_due(db, user_id) == 49_900

    await _pay(db, user_id, date(2026, 11, 17), merchant="NETFLIX *4821")

    overview = await service.get_overview(db, user_id, as_of=TODAY)
    assert overview.components.bills_due_minor == 0
    assert overview.bills == []
    # Pinned to TODAY: the real clock moves the cycle past 25 Nov.
    bill = await service.bill_response(db, user_id, created, TODAY)
    assert bill.paid_on == date(2026, 11, 17)


async def test_a_bill_without_a_key_keeps_reserving_whatever_is_paid(db, sample_user):
    user_id = sample_user.id
    await _bank(db, user_id)
    await _bill(db, user_id)
    await _pay(db, user_id, date(2026, 11, 17))

    assert await _bills_due(db, user_id) == 49_900
    assert (await service.list_bill_responses(db, user_id))[0].paid_on is None


async def test_last_cycles_payment_does_not_release_this_cycles_reservation(db, sample_user):
    user_id = sample_user.id
    await _bank(db, user_id)
    # Due on the 25th: this cycle runs (25 Oct, 25 Nov]. A payment on the 25th of
    # October paid the previous cycle.
    await _bill(db, user_id, payee_match_key="netflix")
    await _pay(db, user_id, date(2026, 10, 25))

    assert await _bills_due(db, user_id) == 49_900

    # Paid a day into the cycle (or a few days early) is the current cycle's.
    await _pay(db, user_id, date(2026, 10, 26))
    assert await _bills_due(db, user_id) == 0


async def test_only_a_posted_spending_expense_for_the_payee_attaches(db, sample_user):
    user_id = sample_user.id
    await _bank(db, user_id)
    await _bill(db, user_id, payee_match_key="netflix")

    await _pay(db, user_id, date(2026, 11, 10), merchant="Spotify")  # another payee
    await _pay(db, user_id, date(2026, 11, 10), direction="refund")  # money back
    await _pay(db, user_id, date(2026, 11, 10), status="needs_review")  # unanswered
    gone = await _pay(db, user_id, date(2026, 11, 10))
    await service.soft_delete_transaction(db, gone)
    assert await _bills_due(db, user_id) == 49_900

    await _pay(db, user_id, date(2026, 11, 10))
    assert await _bills_due(db, user_id) == 0


async def test_a_yearly_bill_is_released_by_a_payment_inside_its_year(db, sample_user):
    user_id = sample_user.id
    await _bank(db, user_id)
    await _bill(
        db,
        user_id,
        name="Prime",
        amount_minor=149_900,
        due_on=date(2026, 11, 27),
        recurrence="yearly",
        payee_match_key="amazon prime",
    )
    # Paid last year's renewal: the previous cycle, so still reserved.
    await _pay(db, user_id, date(2025, 11, 27), merchant="Amazon Prime", minor=149_900)
    assert await _bills_due(db, user_id) == 149_900

    # Renewed early, this cycle.
    await _pay(db, user_id, date(2026, 11, 15), merchant="Amazon Prime", minor=149_900)
    assert await _bills_due(db, user_id) == 0


async def test_an_inactive_bill_never_reserves(db, sample_user):
    user_id = sample_user.id
    await _bank(db, user_id)
    await _bill(db, user_id, is_active=False)

    assert await _bills_due(db, user_id) == 0


# --- Paying Expenses derived per cycle ----------------------------------------


async def test_paying_expenses_are_derived_per_cycle_from_the_payee(db, sample_user):
    user_id = sample_user.id
    bill = await _bill(db, user_id, payee_match_key="netflix", due_on=date(2026, 11, 25))
    october = await _pay(db, user_id, date(2026, 10, 24), merchant="NETFLIX *4821")
    november = await _pay(db, user_id, date(2026, 11, 22), counterparty="Netflix", merchant=None)
    await _pay(db, user_id, date(2026, 11, 22), merchant="Hotstar")

    oct_cycle = await service.bill_cycle_payments(
        db, user_id, bill, occurrence=date(2026, 10, 25), through=date(2026, 11, 19)
    )
    nov_cycle = await service.bill_cycle_payments(
        db, user_id, bill, occurrence=date(2026, 11, 25), through=date(2026, 11, 25)
    )
    dec_cycle = await service.bill_cycle_payments(
        db, user_id, bill, occurrence=date(2026, 12, 25), through=date(2026, 11, 25)
    )

    assert [t.id for t in oct_cycle] == [october.id]
    assert [t.id for t in nov_cycle] == [november.id]
    assert dec_cycle == []


async def test_another_owners_payments_never_attach(db, sample_user):
    other = User(email="other-bills@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    bill = await _bill(db, sample_user.id, payee_match_key="netflix")
    await _pay(db, other.id, date(2026, 11, 10))

    cycle = await service.bill_cycle_payments(
        db, sample_user.id, bill, occurrence=date(2026, 11, 25), through=TODAY
    )
    assert cycle == []


# --- Writes -------------------------------------------------------------------


async def test_the_payee_key_is_kept_as_given_and_can_be_cleared(db, sample_user):
    user_id = sample_user.id
    bill = await _bill(db, user_id, payee_match_key="  Netflix ")
    assert bill.payee_match_key == "netflix"
    # A VPA-shaped detector key must survive verbatim or it would stop matching.
    vpa = await _bill(db, user_id, name="Tea", payee_match_key="paytm d92533186")
    assert vpa.payee_match_key == "paytm d92533186"

    await service.update_bill(db, user_id, bill, {"payee_match_key": ""})
    assert bill.payee_match_key is None

    with pytest.raises(ValueError, match="payee"):
        await _bill(db, user_id, payee_match_key="12")


async def test_a_card_annual_fee_is_a_yearly_bill_on_the_card_account(db, sample_user):
    user_id = sample_user.id
    card = await service.create_account(
        db, user_id, {"name": "Infinia", "kind": "credit_card", "balance_minor": 0}
    )
    fee = await _bill(
        db,
        user_id,
        name="Infinia annual fee",
        amount_minor=1_250_000,
        due_on=date(2027, 1, 10),
        recurrence="yearly",
        account_id=card.id,
    )

    assert fee.account_id == card.id
    assert fee.recurrence == "yearly"
    assert fee.renewal_prompt == "on"
    assert fee.benefit_rule is None


# --- Suggested Bills ----------------------------------------------------------


async def _monthly_netflix(db, user_id):
    for month in (8, 9, 10, 11):
        await _pay(db, user_id, date(2026, month, 3), merchant="Netflix")


async def test_a_monthly_payee_is_suggested_with_a_one_tap_create_payload(db, sample_user):
    user_id = sample_user.id
    await _monthly_netflix(db, user_id)

    suggestions = await service.suggested_bills(db, user_id, as_of=TODAY)

    assert [(s.name, s.cadence, s.recurrence, s.amount_minor) for s in suggestions] == [
        ("Netflix", "monthly", "monthly", 49_900)
    ]
    assert suggestions[0].payee_match_key == "netflix"
    assert suggestions[0].due_on == date(2026, 12, 3)

    bill = await service.create_bill(
        db,
        user_id,
        {
            "name": suggestions[0].name,
            "amount_minor": suggestions[0].amount_minor,
            "due_on": suggestions[0].due_on,
            "recurrence": suggestions[0].recurrence,
            "payee_match_key": suggestions[0].payee_match_key,
        },
    )
    assert bill.payee_match_key == "netflix"
    # Once tracked it is no longer suggested.
    assert await service.suggested_bills(db, user_id, as_of=TODAY) == []


async def test_a_single_annual_charge_is_suggested_as_a_yearly_bill(db, sample_user):
    user_id = sample_user.id
    await _pay(
        db,
        user_id,
        date(2026, 2, 10),
        merchant="HDFC Bank",
        minor=1_250_000,
        title="Infinia annual fee",
    )

    suggestions = await service.suggested_bills(db, user_id, as_of=TODAY)

    assert [(s.cadence, s.recurrence, s.amount_minor, s.due_on) for s in suggestions] == [
        ("likely_yearly", "yearly", 1_250_000, date(2027, 2, 10))
    ]


async def test_a_tracked_payee_is_not_suggested_even_when_paused(db, sample_user):
    user_id = sample_user.id
    await _monthly_netflix(db, user_id)
    await _bill(db, user_id, payee_match_key="netflix", is_active=False)

    assert await service.suggested_bills(db, user_id, as_of=TODAY) == []


# --- "Not a bill" (#533) -------------------------------------------------------


async def test_a_dismissed_payee_is_never_suggested_again_and_undo_restores_it(db, sample_user):
    user_id = sample_user.id
    await _monthly_netflix(db, user_id)

    await service.dismiss_suggested_bill(db, user_id, "netflix")
    await service.dismiss_suggested_bill(db, user_id, "netflix")  # idempotent
    assert await service.suggested_bills(db, user_id, as_of=TODAY) == []

    await service.undismiss_suggested_bill(db, user_id, "netflix")
    await service.undismiss_suggested_bill(db, user_id, "netflix")  # idempotent
    assert [s.payee_match_key for s in await service.suggested_bills(db, user_id, as_of=TODAY)] == [
        "netflix"
    ]


async def test_a_dismissal_belongs_to_its_owner(db, sample_user):
    user_id = sample_user.id
    await _monthly_netflix(db, user_id)
    other = User(email="other@example.com", name="Other", password_hash="x")
    db.add(other)
    await db.commit()

    await service.dismiss_suggested_bill(db, other.id, "netflix")

    assert len(await service.suggested_bills(db, user_id, as_of=TODAY)) == 1


async def test_dismissal_routes_persist_and_undo_the_dismissal(client, db):
    registered = await client.post(
        "/api/auth/register",
        json={"email": "bills-533@example.com", "password": PASSWORD, "name": "B"},
    )
    assert registered.status_code == 200, registered.text
    body = registered.json()
    client.headers["Authorization"] = f"Bearer {body['token']}"
    user_id = body["user"]["id"]
    await _monthly_netflix(db, user_id)

    put = await client.put("/api/finance/bills/suggestions/netflix/dismissal")
    assert put.status_code == 204
    assert await service.suggested_bills(db, user_id, as_of=TODAY) == []

    delete = await client.delete("/api/finance/bills/suggestions/netflix/dismissal")
    assert delete.status_code == 204
    assert len(await service.suggested_bills(db, user_id, as_of=TODAY)) == 1
