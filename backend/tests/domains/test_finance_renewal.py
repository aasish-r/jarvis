"""Renewal prompts (#521): the gate, the raise, the delivery and the four answers.

The gate is a pure function and is driven table-first. The raise and the answers
drive the service with the local day passed in (no wall clock). Delivery is the
notifications schedule (the same rows a task reminder writes) plus a
``finance_renewal`` bell suggestion; the push channel boundary is faked.
"""

from __future__ import annotations

import sys
import types
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core import scheduler as scheduler_module
from app.domains.finance import renewal, service
from app.domains.finance.renewal import RenewalFacts, renewal_gate
from app.domains.notifications.models import Notification, NotificationChannel
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.finance_renewal import FINANCE_RENEWAL
from app.domains.suggestions.finance_review import ACCOUNT_RANK, ROW_RANK
from app.domains.suggestions.models import Suggestion

TODAY = date(2026, 11, 19)


# --- The gate (pure) ----------------------------------------------------------

_YEARLY = {"recurrence": "yearly", "days_until": 7}
_MONTHLY = {"recurrence": "monthly", "days_until": 6}


@pytest.mark.parametrize(
    ("facts", "prompt", "reason"),
    [
        # Yearly Bills and card fees always prompt, 7 days out and no earlier.
        (_YEARLY, True, "yearly"),
        ({**_YEARLY, "days_until": 0}, True, "yearly"),
        ({**_YEARLY, "paid_minor": 100, "got_back_minor": 900}, True, "yearly"),
        ({**_YEARLY, "days_until": 8}, False, "not_due"),
        ({**_YEARLY, "days_until": -1}, False, "not_due"),
        ({"recurrence": "none", "days_until": 3}, False, "not_recurring"),
        # A monthly Bill: value below cost.
        ({**_MONTHLY, "paid_minor": 49_900, "got_back_minor": 10_000}, True, "value_below_cost"),
        ({**_MONTHLY, "paid_minor": 49_900, "got_back_minor": 0}, True, "value_below_cost"),
        # ... got back at or above cost is fine.
        ({**_MONTHLY, "paid_minor": 49_900, "got_back_minor": 49_900}, False, "value_ok"),
        ({**_MONTHLY, "paid_minor": 49_900, "got_back_minor": 90_000}, False, "value_ok"),
        # No attached payments or use this cycle: doubtful only after one cycle of
        # attached payments (the cold-start rule).
        ({**_MONTHLY, "earlier_payments": 1}, True, "no_use"),
        ({**_MONTHLY, "earlier_payments": 0}, False, "value_ok"),
        ({**_MONTHLY, "earlier_payments": 3, "has_use": True}, False, "value_ok"),
        # A payment this cycle is not "no use" (it is judged on value instead).
        (
            {
                **_MONTHLY,
                "earlier_payments": 3,
                "cycle_payments": 1,
                "paid_minor": 5,
                "got_back_minor": 5,
            },
            False,
            "value_ok",
        ),
        # The price went up versus the previous cycle.
        (
            {
                **_MONTHLY,
                "cycle_payments": 1,
                "paid_minor": 5,
                "got_back_minor": 5,
                "price_up": True,
            },
            True,
            "price_up",
        ),
        # At most once a quarter.
        (
            {**_MONTHLY, "paid_minor": 49_900, "days_since_last_prompt": 89},
            False,
            "asked_this_quarter",
        ),
        (
            {**_MONTHLY, "paid_minor": 49_900, "days_since_last_prompt": 90},
            True,
            "value_below_cost",
        ),
        # The quarter limit is monthly-only: a yearly Bill is not rate limited.
        ({**_YEARLY, "days_since_last_prompt": 10}, True, "yearly"),
        # Not due yet.
        ({**_MONTHLY, "days_until": 9, "paid_minor": 49_900}, False, "not_due"),
    ],
)
def test_the_gate(facts, prompt, reason):
    decision = renewal_gate(RenewalFacts(**facts))

    assert (decision.prompt, decision.reason) == (prompt, reason)


# --- Raising --------------------------------------------------------------------


async def _bill(db, user_id, **overrides):
    data = {
        "name": "Netflix",
        "amount_minor": 49_900,
        "due_on": date(2026, 11, 25),
        "recurrence": "monthly",
        "payee_match_key": "netflix",
    }
    data.update(overrides)
    return await service.create_bill(db, user_id, data)


async def _pay(db, user_id, on: date, *, merchant="Netflix", minor=49_900):
    return await service.create_transaction(
        db,
        user_id,
        {
            "occurred_on": on,
            "amount_minor": minor,
            "my_share_minor": minor,
            "direction": "expense",
            "merchant": merchant,
        },
    )


async def _items(db, user_id):
    return list(
        (
            await db.execute(
                select(Suggestion).where(
                    Suggestion.user_id == user_id, Suggestion.type == FINANCE_RENEWAL
                )
            )
        )
        .scalars()
        .all()
    )


async def _pushes(db):
    return list(
        (await db.execute(select(Notification).where(Notification.kind == "finance_renewal")))
        .scalars()
        .all()
    )


async def test_a_yearly_bill_is_raised_once_for_its_cycle(db, sample_user):
    bill = await _bill(
        db, sample_user.id, name="Prime", due_on=date(2026, 11, 25), recurrence="yearly"
    )

    first = await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)
    again = await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)
    tomorrow = await renewal.raise_due_renewals(db, sample_user.id, today=date(2026, 11, 20))

    assert len(first) == 1 and again == [] and tomorrow == []
    (item,) = await _items(db, sample_user.id)
    assert item.status == "pending"
    assert item.parsed_data["bill_id"] == bill.id
    assert item.parsed_data["cycle"] == "2026-11-25"
    assert item.parsed_data["reason"] == "yearly"
    assert item.body_text == "Prime renews on 25 Nov (₹499)."
    (push,) = await _pushes(db)
    assert push.ref_id == f"{bill.id}:2026-11-25"
    assert push.deep_link == f"/?suggestion={item.id}"
    assert push.payload == {"title": "Worth renewing?", "body": item.body_text}


async def test_a_yearly_bill_more_than_a_week_out_waits(db, sample_user):
    await _bill(db, sample_user.id, due_on=date(2026, 12, 20), recurrence="yearly")

    assert await renewal.raise_due_renewals(db, sample_user.id, today=TODAY) == []
    assert await _items(db, sample_user.id) == []


async def test_next_years_cycle_is_a_new_key(db, sample_user):
    await _bill(db, sample_user.id, due_on=date(2026, 11, 25), recurrence="yearly")
    await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)

    await renewal.raise_due_renewals(db, sample_user.id, today=date(2027, 11, 20))

    cycles = sorted(item.parsed_data["cycle"] for item in await _items(db, sample_user.id))
    assert cycles == ["2026-11-25", "2027-11-25"]


async def test_a_monthly_bill_that_paid_for_itself_is_not_asked_about(db, sample_user):
    bill = await _bill(db, sample_user.id)
    await _pay(db, sample_user.id, date(2026, 10, 26))
    # It gave back more than it cost: a manual link counts as saved.
    payment = await _pay(db, sample_user.id, date(2026, 11, 1), merchant="Starbucks", minor=30_000)
    await service.set_transaction_value_link(
        db, sample_user.id, payment, bill=bill, kind="saved", amount_minor=100_000
    )

    assert await renewal.raise_due_renewals(db, sample_user.id, today=TODAY) == []


async def test_a_monthly_bill_that_cost_more_than_it_gave_back_is_asked_about(db, sample_user):
    await _bill(db, sample_user.id)
    await _pay(db, sample_user.id, date(2026, 10, 26))

    (item,) = await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)

    assert item.parsed_data["reason"] == "value_below_cost"


async def test_cold_start_a_new_monthly_bill_with_no_history_is_left_alone(db, sample_user):
    await _bill(db, sample_user.id)

    assert await renewal.raise_due_renewals(db, sample_user.id, today=TODAY) == []


async def test_a_monthly_bill_that_went_quiet_after_a_cycle_of_payments_is_asked_about(
    db, sample_user
):
    await _bill(db, sample_user.id)
    await _pay(db, sample_user.id, date(2026, 9, 26))  # an earlier cycle was paid
    # Nothing this cycle: no payment, no use.

    (item,) = await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)

    assert item.parsed_data["reason"] == "no_use"


async def test_a_price_rise_is_asked_about(db, sample_user):
    bill = await _bill(db, sample_user.id, amount_minor=64_900)
    await _pay(db, sample_user.id, date(2026, 9, 26), minor=49_900)
    # This cycle's payment is dearer. It is also paid for itself via a link.
    payment = await _pay(db, sample_user.id, date(2026, 11, 1), minor=64_900)
    await service.set_transaction_value_link(
        db, sample_user.id, payment, bill=bill, kind="saved", amount_minor=900_000
    )

    (item,) = await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)

    assert item.parsed_data["reason"] == "price_up"


async def test_a_monthly_bill_is_asked_at_most_once_a_quarter(db, sample_user):
    bill = await _bill(db, sample_user.id)
    await _pay(db, sample_user.id, date(2026, 10, 26))
    await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)
    # The owner answers; the next month's renewal is within the quarter.
    await renewal.answer_renewal(db, sample_user.id, bill.id, "2026-11-25", "keep")
    await _pay(db, sample_user.id, date(2026, 11, 26))

    assert await renewal.raise_due_renewals(db, sample_user.id, today=date(2026, 12, 20)) == []
    # A quarter on, it is asked again.
    later = await renewal.raise_due_renewals(db, sample_user.id, today=date(2027, 2, 20))
    assert len(later) == 1


async def test_a_bill_set_to_never_or_stopped_or_one_off_is_not_asked(db, sample_user):
    await _bill(db, sample_user.id, name="A", recurrence="yearly", renewal_prompt="never")
    stopped = await _bill(db, sample_user.id, name="B", recurrence="yearly")
    await service.update_bill(db, sample_user.id, stopped, {"is_active": False})
    await _bill(db, sample_user.id, name="C", recurrence="none", due_on=date(2026, 11, 22))

    assert await renewal.raise_due_renewals(db, sample_user.id, today=TODAY) == []


async def test_other_owners_bills_are_never_read(db, sample_user):
    from app.core.models import User

    other = User(email="o@e.com", password_hash="x", name="O")
    db.add(other)
    await db.flush()
    await _bill(db, other.id, recurrence="yearly")

    assert await renewal.raise_due_renewals(db, sample_user.id, today=TODAY) == []


async def test_a_pending_prompt_goes_stale_when_the_bill_stops(db, sample_user):
    bill = await _bill(db, sample_user.id, recurrence="yearly")
    await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)

    await service.update_bill(db, sample_user.id, bill, {"is_active": False})

    (item,) = await _items(db, sample_user.id)
    assert (item.status, item.parsed_data["resolved_by"]) == ("dismissed", "system")
    (push,) = await _pushes(db)
    assert push.status == "cancelled"


# --- Delivery: the bell rank and the push ---------------------------------------


def test_the_bell_ranks_a_renewal_above_every_money_question():
    renewal_item = Suggestion(type=FINANCE_RENEWAL, body_text="x", parsed_data={})
    account = Suggestion(type="finance_review", body_text="x", parsed_data={"ref_type": "account"})
    row = Suggestion(type="finance_review", body_text="x", parsed_data={"ref_type": "row"})
    task = Suggestion(type="task", body_text="x", parsed_data={})
    offer = Suggestion(type="coaching_offer", body_text="x", parsed_data={})

    ordered = coaching_suggestions.sort_bell_order([row, account, renewal_item, task, offer])

    assert ordered == [offer, task, renewal_item, account, row]
    assert coaching_suggestions.suggestion_bell_rank(renewal_item) < ACCOUNT_RANK < ROW_RANK
    assert coaching_suggestions.is_opened_not_approved(FINANCE_RENEWAL)


async def test_the_push_is_not_gated_by_the_coach_push_level(db, sample_user):
    from app.domains.settings import service as settings_service

    user_settings = await settings_service.get_or_create(db, sample_user.id)
    user_settings.push_level = 1
    await db.flush()
    await _bill(db, sample_user.id, recurrence="yearly")

    await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)

    assert len(await _items(db, sample_user.id)) == 1
    assert len(await _pushes(db)) == 1


async def test_the_push_reaches_the_existing_channels(db, sample_user, monkeypatch):
    # The transports need firebase_admin and pywebpush, which a dev machine may
    # lack: fake those modules so the dispatcher imports, then fake the channel
    # boundary itself.
    for name, attrs in (
        ("firebase_admin", {"credentials": object(), "messaging": object()}),
        ("firebase_admin.credentials", {}),
        ("firebase_admin.messaging", {}),
        ("pywebpush", {"WebPushException": Exception, "webpush": lambda **_: None}),
    ):
        try:
            __import__(name)
        except ImportError:
            stub = types.ModuleType(name)
            for key, value in attrs.items():
                setattr(stub, key, value)
            monkeypatch.setitem(sys.modules, name, stub)
    from app.domains.notifications import dispatch

    db.add(
        NotificationChannel(
            user_id=sample_user.id,
            kind="web_push",
            token='{"endpoint":"https://x","keys":{"p256dh":"a","auth":"b"}}',
        )
    )
    await _bill(db, sample_user.id, recurrence="yearly")
    await renewal.raise_due_renewals(db, sample_user.id, today=TODAY)
    send = AsyncMock()

    with patch.object(dispatch.web_push, "send", send):
        await dispatch.dispatch_due(db)

    (push,) = await _pushes(db)
    assert push.status == "sent"
    assert send.await_args.kwargs["kind"] == "finance_renewal"
    assert send.await_args.kwargs["title"] == "Worth renewing?"


# --- The answers ----------------------------------------------------------------


async def _raised(db, user_id, **bill_overrides):
    bill = await _bill(db, user_id, recurrence="yearly", **bill_overrides)
    (item,) = await renewal.raise_due_renewals(db, user_id, today=TODAY)
    return bill, item


async def test_keep_resolves_this_cycle_only(db, sample_user):
    bill, item = await _raised(db, sample_user.id)

    answered = await renewal.answer_renewal(db, sample_user.id, bill.id, "2026-11-25", "keep")

    assert answered.answer == "keep"
    await db.refresh(item)
    assert (item.status, item.parsed_data["answer"]) == ("approved", "keep")
    await db.refresh(bill)
    assert bill.is_active and bill.renewal_prompt == "on"
    # Not raised again for the same cycle.
    assert await renewal.raise_due_renewals(db, sample_user.id, today=date(2026, 11, 21)) == []
    (push,) = await _pushes(db)
    assert push.status == "cancelled"


async def test_cancel_stops_the_bill_and_reminds_the_owner_to_cancel_with_the_provider(
    db, sample_user
):
    bill, item = await _raised(db, sample_user.id)

    answered = await renewal.answer_renewal(db, sample_user.id, bill.id, "2026-11-25", "cancel")

    await db.refresh(bill)
    await db.refresh(item)
    assert bill.is_active is False
    assert (item.status, item.parsed_data["answer"]) == ("approved", "cancel")
    assert "cancel with the provider" in answered.summary
    assert answered.before == {"is_active": True, "renewal_prompt": "on"}


async def test_not_now_persists_and_suppresses_until_the_next_cycle(db, sample_user):
    bill, item = await _raised(db, sample_user.id)

    await renewal.answer_renewal(db, sample_user.id, bill.id, "2026-11-25", "not_now")
    await db.commit()

    await db.refresh(item)
    assert (item.status, item.parsed_data["answer"]) == ("dismissed", "not_now")
    await db.refresh(bill)
    assert bill.is_active and bill.renewal_prompt == "on"
    # Every day of this cycle: silent.
    for day in (date(2026, 11, 20), date(2026, 11, 24), date(2026, 11, 25)):
        assert await renewal.raise_due_renewals(db, sample_user.id, today=day) == []
    # The next cycle asks again.
    again = await renewal.raise_due_renewals(db, sample_user.id, today=date(2027, 11, 20))
    assert [i.parsed_data["cycle"] for i in again] == ["2027-11-25"]


async def test_dont_raise_again_persists_never_and_can_be_turned_back_on(db, sample_user):
    bill, item = await _raised(db, sample_user.id)

    await renewal.answer_renewal(db, sample_user.id, bill.id, "2026-11-25", "never")
    await db.commit()

    await db.refresh(bill)
    await db.refresh(item)
    assert bill.renewal_prompt == "never" and bill.is_active
    assert (item.status, item.parsed_data["answer"]) == ("dismissed", "never")
    assert await renewal.raise_due_renewals(db, sample_user.id, today=date(2027, 11, 20)) == []
    # Reversible in the Bill's settings.
    await service.update_bill(db, sample_user.id, bill, {"renewal_prompt": "on"})
    assert len(await renewal.raise_due_renewals(db, sample_user.id, today=date(2027, 11, 20))) == 1


async def test_an_answered_prompt_cannot_be_answered_twice(db, sample_user):
    bill, _item = await _raised(db, sample_user.id)
    await renewal.answer_renewal(db, sample_user.id, bill.id, "2026-11-25", "keep")

    with pytest.raises(ValueError, match="already answered"):
        await renewal.answer_renewal(db, sample_user.id, bill.id, "2026-11-25", "cancel")
    with pytest.raises(ValueError, match="one of"):
        await renewal.answer_renewal(db, sample_user.id, bill.id, "2026-11-25", "maybe")


# --- The scheduler job ------------------------------------------------------------


async def test_the_job_runs_in_each_owners_local_morning_only(monkeypatch):
    raised = AsyncMock()
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("ist", "Isha", "Asia/Kolkata"), ("utc", "Uma", "UTC")]),
    )
    monkeypatch.setattr(scheduler_module, "raise_renewal_prompts_for_user", raised)

    # 03:30 UTC is 09:00 in Kolkata and 03:30 in UTC.
    await scheduler_module._finance_renewals_job(now=datetime(2026, 11, 19, 3, 35, tzinfo=UTC))

    raised.assert_awaited_once_with("ist", date(2026, 11, 19))


async def test_one_owners_failure_does_not_stop_the_rest(monkeypatch):
    raised = AsyncMock(side_effect=[RuntimeError("boom"), None])
    monkeypatch.setattr(
        scheduler_module,
        "list_user_timezones",
        AsyncMock(return_value=[("a", "A", "UTC"), ("b", "B", "UTC")]),
    )
    monkeypatch.setattr(scheduler_module, "raise_renewal_prompts_for_user", raised)

    await scheduler_module._finance_renewals_job(now=datetime(2026, 11, 19, 9, 35, tzinfo=UTC))

    assert raised.await_count == 2


def test_the_job_is_registered_hourly():
    scheduler_module.register_jobs()

    job = scheduler_module.scheduler.get_job("finance_renewals")

    assert job is not None and "35" in str(job.trigger)
