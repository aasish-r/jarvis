"""Value links and the Bill value ledger over the service and HTTP seams (#520)."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.domains.finance import service
from app.domains.finance.models import FinanceValueLink

DAY = date(2026, 11, 19)
RULE = {"kind": "percent_off", "rate": 0.10, "payee_match_key": "pantaloons"}


async def _spend(db, user_id, on, minor, merchant, **extra):
    return await service.create_transaction(
        db,
        user_id,
        {
            "occurred_on": on,
            "amount_minor": minor,
            "my_share_minor": minor,
            "direction": extra.pop("direction", "expense"),
            "merchant": merchant,
            **extra,
        },
    )


async def _club(db, user_id, **extra):
    return await service.create_bill(
        db,
        user_id,
        {
            "name": "Pantaloons club",
            "amount_minor": 50_000,
            "due_on": date(2026, 11, 25),
            "recurrence": "monthly",
            "payee_match_key": "pantaloons club",
            "benefit_rule": RULE,
            **extra,
        },
    )


async def _value(db, user_id, bill):
    response = await service.bill_response(db, user_id, bill, DAY)
    return response.value


async def test_a_benefit_rule_derives_a_saving_on_matching_posted_expenses(db, sample_user):
    uid = sample_user.id
    bill = await _club(db, uid)
    await _spend(db, uid, date(2026, 11, 5), 90_000, "Pantaloons")
    await _spend(db, uid, date(2026, 11, 6), 10_000, "Zudio")  # another payee
    await _spend(db, uid, date(2026, 11, 7), 90_000, "Pantaloons", status="needs_review")
    await _spend(db, uid, date(2026, 10, 20), 90_000, "Pantaloons")  # before the cycle

    value = await _value(db, uid, bill)

    assert value.saved_minor == 10_000
    assert value.last_used_on == date(2026, 11, 5)
    assert value.paid_minor == 0


async def test_a_refund_of_a_matching_purchase_takes_the_saving_back(db, sample_user):
    uid = sample_user.id
    bill = await _club(db, uid)
    await _spend(db, uid, date(2026, 11, 5), 90_000, "Pantaloons")
    await _spend(db, uid, date(2026, 11, 8), 90_000, "Pantaloons", direction="refund")

    assert await _value(db, uid, bill) is None


async def test_a_manual_link_replaces_the_derived_saving_for_the_same_expense(db, sample_user):
    uid = sample_user.id
    bill = await _club(db, uid)
    tx = await _spend(db, uid, date(2026, 11, 5), 90_000, "Pantaloons")
    await _spend(db, uid, date(2026, 11, 9), 45_000, "Pantaloons")

    await service.set_transaction_value_link(
        db, uid, tx, bill=bill, kind="saved", amount_minor=7_500
    )

    value = await _value(db, uid, bill)
    assert value.saved_minor == 7_500 + 5_000  # by hand + the other row by rule: no double count


async def test_cashback_on_the_card_counts_as_earned_by_its_fee_bill(db, sample_user):
    uid = sample_user.id
    card = await service.create_account(
        db, uid, {"name": "Infinia", "kind": "credit_card", "balance_minor": 0}
    )
    other = await service.create_account(
        db, uid, {"name": "Other", "kind": "credit_card", "balance_minor": 0}
    )
    fee = await service.create_bill(
        db,
        uid,
        {
            "name": "Infinia fee",
            "amount_minor": 1_250_000,
            "due_on": date(2027, 1, 10),
            "recurrence": "yearly",
            "account_id": card.id,
            "payee_match_key": "hdfc bank fee",
        },
    )
    await _spend(db, uid, date(2026, 1, 12), 1_250_000, "HDFC Bank Fee")
    await _spend(
        db,
        uid,
        date(2026, 6, 1),
        40_000,
        "HDFC",
        direction="refund",
        cashback=True,
        account_id=card.id,
    )
    await _spend(
        db,
        uid,
        date(2026, 6, 2),
        99_000,
        "HDFC",
        direction="refund",
        cashback=True,
        account_id=other.id,
    )
    await _spend(db, uid, date(2026, 6, 3), 5_000, "Amazon", direction="refund", account_id=card.id)

    value = await _value(db, uid, fee)

    assert (value.paid_minor, value.earned_minor, value.got_back_minor) == (
        1_250_000,
        40_000,
        40_000,
    )
    assert value.net_minor == 40_000 - 1_250_000
    assert value.last_used_on == date(2026, 6, 1)


async def test_a_manual_earned_link_replaces_the_same_cashback_row(db, sample_user):
    uid = sample_user.id
    card = await service.create_account(
        db, uid, {"name": "Infinia", "kind": "credit_card", "balance_minor": 0}
    )
    fee = await service.create_bill(
        db,
        uid,
        {
            "name": "Infinia fee",
            "amount_minor": 100,
            "due_on": date(2027, 1, 10),
            "recurrence": "yearly",
            "account_id": card.id,
        },
    )
    credit = await _spend(
        db,
        uid,
        date(2026, 6, 1),
        40_000,
        "HDFC",
        direction="refund",
        cashback=True,
        account_id=card.id,
    )
    await service.set_transaction_value_link(
        db, uid, credit, bill=fee, kind="earned", amount_minor=30_000
    )

    assert (await _value(db, uid, fee)).earned_minor == 30_000


async def test_one_link_per_expense_clear_and_a_deleted_expense_drops_out(db, sample_user):
    uid = sample_user.id
    bill = await _club(db, uid, benefit_rule=None)
    tx = await _spend(db, uid, date(2026, 11, 5), 90_000, "Pantaloons")
    await service.set_transaction_value_link(db, uid, tx, bill=bill, kind="saved", amount_minor=100)
    await service.set_transaction_value_link(
        db, uid, tx, bill=bill, kind="earned", amount_minor=300
    )

    link = await service.get_transaction_value_link(db, uid, tx)
    assert (link.kind, link.amount_minor, link.bill_name) == ("earned", 300, "Pantaloons club")
    assert (await _value(db, uid, bill)).earned_minor == 300

    await service.soft_delete_transaction(db, tx)
    assert await _value(db, uid, bill) is None
    await service.restore_transaction(db, tx)
    assert (await _value(db, uid, bill)).earned_minor == 300

    assert await service.clear_transaction_value_link(db, uid, tx) is True
    assert await service.get_transaction_value_link(db, uid, tx) is None
    assert await service.clear_transaction_value_link(db, uid, tx) is False


async def test_the_ledger_is_per_cycle_and_includes_paid(db, sample_user):
    uid = sample_user.id
    bill = await _club(db, uid)
    await _spend(db, uid, date(2026, 11, 2), 50_000, "Pantaloons Club")
    tx = await _spend(db, uid, date(2026, 11, 5), 90_000, "Pantaloons")
    old = await _spend(db, uid, date(2026, 10, 25), 90_000, "Pantaloons")  # the previous cycle

    await service.set_transaction_value_link(
        db, uid, old, bill=bill, kind="saved", amount_minor=9_999
    )

    value = await _value(db, uid, bill)
    assert value.paid_minor == 50_000
    assert value.saved_minor == 10_000
    assert value.net_minor == 10_000 - 50_000
    assert tx.id


async def test_a_bill_that_never_paid_or_gave_back_has_no_ledger(db, sample_user):
    bill = await _club(db, sample_user.id)
    assert await _value(db, sample_user.id, bill) is None


async def test_benefit_rule_validation_and_deleting_a_bill_removes_its_links(db, sample_user):
    uid = sample_user.id
    with pytest.raises(ValueError, match="rate"):
        await _club(db, uid, benefit_rule={**RULE, "rate": 1.5})
    bill = await _club(db, uid)
    tx = await _spend(db, uid, date(2026, 11, 5), 90_000, "Pantaloons")
    await service.set_transaction_value_link(db, uid, tx, bill=bill, kind="saved", amount_minor=5)

    updated = await service.update_bill(db, uid, bill, {"benefit_rule": {}})
    assert updated.benefit_rule is None

    await service.delete_bill(db, bill)
    assert (await db.execute(select(FinanceValueLink))).scalars().all() == []


# --- HTTP ---------------------------------------------------------------------


async def _auth(client, email):
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": "secret123", "name": "M"}
    )
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}


async def test_the_value_link_routes_are_owner_scoped_and_the_bill_carries_its_ledger(client):
    headers = await _auth(client, "value@example.com")
    other = await _auth(client, "other@example.com")
    bill = (
        await client.post(
            "/api/finance/bills",
            headers=headers,
            json={
                "name": "Club",
                "amount_minor": 100,
                "due_on": (date.today() + timedelta(days=30)).isoformat(),
                "recurrence": "yearly",
                "benefit_rule": RULE,
            },
        )
    ).json()
    assert bill["benefit_rule"] == RULE
    expense = (
        await client.post(
            "/api/finance/transactions",
            headers=headers,
            json={
                "occurred_on": date.today().isoformat(),
                "amount_minor": 90_000,
                "merchant": "Pantaloons",
                "direction": "expense",
            },
        )
    ).json()
    url = f"/api/finance/transactions/{expense['id']}/value-link"

    assert (await client.get(url, headers=headers)).json() is None
    put = await client.put(
        url, headers=headers, json={"bill_id": bill["id"], "kind": "saved", "amount_minor": 4_000}
    )
    assert put.status_code == 200, put.text
    assert put.json()["bill_name"] == "Club"
    assert (await client.get(url, headers=headers)).json()["amount_minor"] == 4_000

    assert (await client.get(url, headers=other)).status_code == 404
    assert (
        await client.put(
            url, headers=other, json={"bill_id": bill["id"], "kind": "saved", "amount_minor": 1}
        )
    ).status_code == 404
    missing = await client.put(
        url, headers=headers, json={"bill_id": "nope", "kind": "saved", "amount_minor": 1}
    )
    assert missing.status_code == 404
    bad = await client.put(
        url, headers=headers, json={"bill_id": bill["id"], "kind": "saved", "amount_minor": 0}
    )
    assert bad.status_code == 422

    listing = (await client.get("/api/finance/bills", headers=headers)).json()
    assert listing[0]["value"]["saved_minor"] == 4_000

    assert (await client.delete(url, headers=headers)).status_code == 204
    assert (await client.get(url, headers=headers)).json() is None
    refused = await client.patch(
        f"/api/finance/bills/{bill['id']}",
        headers=headers,
        json={"benefit_rule": {"kind": "percent_off", "rate": 9, "payee_match_key": "x"}},
    )
    assert refused.status_code == 400


# --- Card statements (#528) ---------------------------------------------------


async def _statement(db, uid, account_id):
    from app.domains.finance.capture.models import FinanceCardStatement, FinanceSourceRecord

    record = FinanceSourceRecord(user_id=uid, source="gmail", external_message_id="m-card")
    db.add(record)
    await db.flush()
    db.add(
        FinanceCardStatement(
            user_id=uid,
            source_record_id=record.id,
            issuer="hdfc",
            account_id=account_id,
            status="ok",
            period_start=date(2026, 10, 16),
            period_end=date(2026, 11, 15),
            annual_fee_minor=250_000,
            cashback_minor=15_000 + 9_000,
            lines_json=[
                {"kind": "annual_fee", "on": "2026-11-11", "amount_minor": 250_000},
                {"kind": "cashback", "on": "2026-11-12", "amount_minor": 15_000},
                {"kind": "cashback", "on": "2026-11-13", "amount_minor": 9_000},
            ],
        )
    )
    await db.flush()


async def test_statement_only_cashback_and_fee_join_the_fee_bill_ledger(db, sample_user):
    uid = sample_user.id
    card = await service.create_account(
        db, uid, {"name": "Infinia", "kind": "credit_card", "balance_minor": 0}
    )
    fee = await service.create_bill(
        db,
        uid,
        {
            "name": "Infinia fee",
            "amount_minor": 250_000,
            "due_on": date(2027, 1, 10),
            "recurrence": "yearly",
            "account_id": card.id,
        },
    )
    # An alert already booked the 12 Nov cashback as a flagged credit.
    await _spend(
        db,
        uid,
        date(2026, 11, 12),
        15_000,
        "HDFC",
        direction="refund",
        cashback=True,
        account_id=card.id,
    )
    await _statement(db, uid, card.id)

    value = await _value(db, uid, fee)

    # 150 booked by the alert + 90 only the statement knows; the fee line no alert
    # booked counts as paid.
    assert value.earned_minor == 24_000
    assert value.paid_minor == 250_000
    assert value.net_minor == 24_000 - 250_000
