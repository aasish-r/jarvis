"""Wallet read side: balances derived from what was stated, this month's spend, the
wallets endpoint and Available untouched (#544)."""

from datetime import UTC, datetime, timedelta

from app.core.time import today as local_today
from app.core.time import user_tz
from app.domains.finance import service, wallets
from app.domains.finance.schemas import WalletResponse

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


async def _wallet(db, user_id, name="Amazon Pay", **extra):
    """A wallet as capture discovers it: no balance stated."""
    data = {"name": name, "kind": "wallet", "institution": "Amazon Pay", **extra}
    return await service.create_account(db, user_id, data)


async def _bank(db, user_id, balance=8_430_000):
    return await service.create_account(
        db, user_id, {"name": "HDFC", "kind": "bank", "last4": "2210", "balance_minor": balance}
    )


async def _row(db, user_id, account, amount, day, **extra):
    data = {"amount_minor": amount, "account_id": account.id, "occurred_on": day, **extra}
    return await service.create_transaction(db, user_id, data)


async def _state(db, user_id, account, balance, at=None):
    """The owner types a balance (an account PATCH), optionally as of a given moment."""
    data = {"balance_minor": balance}
    if at is not None:
        data["balance_as_of"] = at
    return await service.update_account(db, user_id, account, data)


async def _only(db, user_id) -> WalletResponse:
    result = await wallets.wallets_response(db, user_id)
    assert len(result.wallets) == 1
    return result.wallets[0]


async def test_no_wallet_is_an_empty_read(db, sample_user):
    result = await wallets.wallets_response(db, sample_user.id)
    assert result.wallets == []
    assert result.total_balance_minor is None
    assert wallets.wallets_summary(result) == []


async def test_a_discovered_wallet_has_no_balance_but_counts_its_spend(db, sample_user):
    uid = sample_user.id
    today = await local_today(db, uid)
    wallet = await _wallet(db, uid)
    await _row(db, uid, wallet, 48_831, today, merchant="IRCTC APP.")

    item = await _only(db, uid)
    assert item.balance_minor is None
    assert item.spent_this_month_minor == 48_831
    assert wallets.wallet_label(item) == ("Amazon Pay: balance not set · ₹488.31 spent this month")


async def test_later_rows_move_a_stated_balance_and_edits_and_deletes_follow(db, sample_user):
    uid = sample_user.id
    today = await local_today(db, uid)
    wallet = await _wallet(db, uid)
    await _state(db, uid, wallet, 172_831, at=datetime(2020, 1, 1))  # long ago

    paid = await _row(db, uid, wallet, 48_831, today)
    assert (await _only(db, uid)).balance_minor == 124_000

    await service.update_transaction(db, uid, paid, {"amount_minor": 50_000})
    assert (await _only(db, uid)).balance_minor == 122_831

    await service.soft_delete_transaction(db, paid)
    assert (await _only(db, uid)).balance_minor == 172_831

    await service.restore_transaction(db, paid)
    assert (await _only(db, uid)).balance_minor == 122_831


async def test_a_row_dated_before_the_statement_is_already_in_it(db, sample_user):
    """A re-read of old mail books an old payment: the typed balance already has it."""
    uid = sample_user.id
    today = await local_today(db, uid)
    wallet = await _wallet(db, uid)
    await _state(db, uid, wallet, 100_000)  # typed now
    await _row(db, uid, wallet, 20_000, today - timedelta(days=3))
    assert (await _only(db, uid)).balance_minor == 100_000


async def test_same_day_rows_count_only_when_booked_after_the_statement(db, sample_user):
    uid = sample_user.id
    stated_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=30)
    # The statement's own owner-local day (not "today": the two differ near midnight).
    day = stated_at.replace(tzinfo=UTC).astimezone(await user_tz(db, uid)).date()
    wallet = await _wallet(db, uid)
    before = await _row(db, uid, wallet, 10_000, day)
    before.created_at = stated_at - timedelta(minutes=5)  # booked before the owner typed it
    await _state(db, uid, wallet, 100_000, at=stated_at)
    assert (await _only(db, uid)).balance_minor == 100_000

    after = await _row(db, uid, wallet, 5_000, day)
    after.created_at = stated_at + timedelta(minutes=5)  # it left the wallet since
    await db.flush()
    assert (await _only(db, uid)).balance_minor == 95_000


async def test_top_ups_and_refunds_raise_it_and_waiting_rows_do_not_count(db, sample_user):
    uid = sample_user.id
    today = await local_today(db, uid)
    wallet = await _wallet(db, uid)
    bank = await _bank(db, uid)
    await _state(db, uid, wallet, 0, at=datetime(2020, 1, 1))

    await _row(
        db, uid, bank, 50_000, today, direction="transfer", counter_account_id=wallet.id
    )  # bank -> Amazon Pay
    await _row(db, uid, wallet, 2_500, today, direction="refund", cashback=True)
    await _row(db, uid, wallet, 9_999, today, status="needs_review")

    item = await _only(db, uid)
    assert item.balance_minor == 52_500
    assert item.spent_this_month_minor == -2_500  # a refund lowers spending; top-ups never count


async def test_a_wallet_never_changes_available(db, sample_user):
    uid = sample_user.id
    await _bank(db, uid)
    before = await service.get_overview(db, uid)
    wallet = await _wallet(db, uid)
    await _state(db, uid, wallet, 500_000)
    await _row(db, uid, wallet, 48_831, await local_today(db, uid))
    after = await service.get_overview(db, uid)
    assert after.available_minor == before.available_minor
    assert after.components.money_on_hand_minor == before.components.money_on_hand_minor


async def _auth(client, email):
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "name": "W"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def test_wallets_endpoint_and_accounts_list_show_the_current_balance(db, client):
    headers, uid = await _auth(client, "wallets@example.com")
    other_headers, _ = await _auth(client, "other-wallets@example.com")
    created = await client.post(
        "/api/finance/accounts",
        headers=headers,
        json={"name": "Amazon Pay", "kind": "wallet", "balance_minor": 172_831},
    )
    assert created.status_code == 200, created.text
    wallet = await service.get_account(db, uid, created.json()["id"])
    wallet.balance_as_of = datetime(2020, 1, 1)  # typed long before the payment below
    await _row(db, uid, wallet, 48_831, await local_today(db, uid))
    await db.commit()

    mine = (await client.get("/api/finance/wallets", headers=headers)).json()
    assert mine["wallets"][0]["balance_minor"] == 124_000
    assert mine["wallets"][0]["spent_this_month_minor"] == 48_831
    assert mine["total_balance_minor"] == 124_000

    listed = (await client.get("/api/finance/accounts", headers=headers)).json()
    assert [a["balance_minor"] for a in listed if a["kind"] == "wallet"] == [124_000]

    theirs = (await client.get("/api/finance/wallets", headers=other_headers)).json()
    assert theirs["wallets"] == []
    assert (await client.get("/api/finance/wallets")).status_code in (401, 403)
