"""Money HTTP surface (#326): owner scoping, effects and the REST shapes.

The router is exercised through the authenticated client fixture, so these tests
cover the same path the web app will call. The money arithmetic itself is pinned
at the service seam; here the contract is scoping, effect declarations and the
wire shapes.
"""

from datetime import date, timedelta

import pytest

from app.domains.tasks.models import Task

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


async def _auth(client, email: str) -> tuple[dict, str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "name": "Money"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


@pytest.fixture
async def auth(client):
    headers, user_id = await _auth(client, "money@example.com")
    return headers, user_id


async def _create_account(client, headers, *, kind="bank", balance=5_000_000, name="HDFC"):
    response = await client.post(
        "/api/finance/accounts",
        headers=headers,
        json={"name": name, "kind": kind, "balance_minor": balance},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _log(client, headers, **overrides):
    payload = {
        "amount_minor": 600_000,
        "my_share_minor": 200_000,
        "occurred_on": "2026-10-26",
        "head": "Dining",
        "merchant": "Toit",
        "note": "₹4,000 to come back",
    }
    payload.update(overrides)
    return await client.post("/api/finance/transactions", headers=headers, json=payload)


async def test_money_flow_through_rest(client, auth):
    headers, _ = auth
    bank = await _create_account(client, headers)
    card = await _create_account(
        client, headers, kind="credit_card", balance=1_000_000, name="Infinia"
    )
    assert {bank["kind"], card["kind"]} == {"bank", "credit_card"}

    heads = (await client.get("/api/finance/heads", headers=headers)).json()
    assert len(heads) == 8
    dining = next(head for head in heads if head["name"] == "Dining")

    created = await _log(client, headers)
    assert created.status_code == 200, created.text
    transaction = created.json()
    assert transaction["amount_minor"] == 600_000
    assert transaction["my_share_minor"] == 200_000
    assert transaction["head_name"] == "Dining"
    assert "finance" in created.headers.get("x-data-effects", "")

    listing = await client.get("/api/finance/transactions", headers=headers)
    assert listing.status_code == 200
    body = listing.json()
    assert body["count"] == 1
    assert body["total_minor"] == 200_000

    filtered = await client.get(
        "/api/finance/transactions",
        headers=headers,
        params={"head_id": dining["id"], "one_off": "false"},
    )
    assert filtered.json()["count"] == 1
    assert filtered.json()["total_minor"] == 200_000

    overview = await client.get(
        "/api/finance/overview", headers=headers, params={"as_of": "2026-10-30"}
    )
    assert overview.status_code == 200
    payload = overview.json()
    assert payload["window"] == {"start": "2026-10-30", "end": "2026-11-29"}
    assert payload["components"]["money_on_hand_minor"] == 5_000_000
    assert payload["components"]["card_dues_minor"] == 1_000_000
    assert payload["components"]["buffer_minor"] == 1_000_000
    assert payload["available_minor"] == 3_000_000
    assert payload["month"]["total_minor"] == 200_000

    patched = await client.patch(
        f"/api/finance/transactions/{transaction['id']}",
        headers=headers,
        json={"my_share_minor": 150_000, "one_off": True},
    )
    assert patched.status_code == 200
    assert patched.json()["my_share_minor"] == 150_000
    assert patched.json()["one_off"] is True

    deleted = await client.delete(f"/api/finance/transactions/{transaction['id']}", headers=headers)
    assert deleted.status_code == 204
    empty = await client.get("/api/finance/transactions", headers=headers)
    assert empty.json()["count"] == 0

    restored = await client.post(
        f"/api/finance/transactions/{transaction['id']}/restore", headers=headers
    )
    assert restored.status_code == 200
    assert restored.json()["my_share_minor"] == 150_000


async def test_owner_scoping_across_every_money_read_and_write(client, auth):
    first_headers, _ = auth
    transaction = (await _log(client, first_headers)).json()
    second_headers, _ = await _auth(client, "other@example.com")

    listing = await client.get("/api/finance/transactions", headers=second_headers)
    assert listing.json()["count"] == 0
    overview = await client.get(
        "/api/finance/overview", headers=second_headers, params={"as_of": "2026-10-30"}
    )
    assert overview.json()["accounts"] == []
    patched = await client.patch(
        f"/api/finance/transactions/{transaction['id']}",
        headers=second_headers,
        json={"my_share_minor": 1},
    )
    assert patched.status_code == 404
    deleted = await client.delete(
        f"/api/finance/transactions/{transaction['id']}", headers=second_headers
    )
    assert deleted.status_code == 404


async def test_settings_defaults_and_update_move_the_window(client, auth):
    headers, _ = auth

    settings = (await client.get("/api/finance/settings", headers=headers)).json()
    assert settings["payday_day"] == 29
    assert settings["buffer_minor"] == 1_000_000

    updated = await client.put(
        "/api/finance/settings",
        headers=headers,
        json={"payday_day": 5, "buffer_minor": 200_000},
    )
    assert updated.status_code == 200
    assert updated.json()["payday_day"] == 5
    assert "finance" in updated.headers.get("x-data-effects", "")

    overview = (
        await client.get("/api/finance/overview", headers=headers, params={"as_of": "2026-10-30"})
    ).json()
    assert overview["window"]["end"] == "2026-11-05"
    assert overview["components"]["buffer_minor"] == 200_000


async def test_bills_crud_feeds_available(client, auth):
    headers, _ = auth
    future = date.today() + timedelta(days=20)

    created = await client.post(
        "/api/finance/bills",
        headers=headers,
        json={
            "name": "Broadband",
            "amount_minor": 100_000,
            "due_on": future.isoformat(),
            "recurrence": "monthly",
        },
    )
    assert created.status_code == 200, created.text
    bill = created.json()
    assert bill["next_due_on"] == future.isoformat()
    assert "finance" in created.headers.get("x-data-effects", "")

    overview = (
        await client.get(
            "/api/finance/overview",
            headers=headers,
            params={"as_of": (future - timedelta(days=1)).isoformat()},
        )
    ).json()
    assert overview["components"]["bills_due_minor"] == 100_000
    assert [row["name"] for row in overview["bills"]] == ["Broadband"]

    patched = await client.patch(
        f"/api/finance/bills/{bill['id']}",
        headers=headers,
        json={"amount_minor": 120_000, "is_active": False},
    )
    assert patched.status_code == 200
    assert patched.json()["amount_minor"] == 120_000

    listing = await client.get("/api/finance/bills", headers=headers)
    assert listing.json() == []
    inactive = await client.get(
        "/api/finance/bills", headers=headers, params={"include_inactive": "true"}
    )
    assert len(inactive.json()) == 1

    deleted = await client.delete(f"/api/finance/bills/{bill['id']}", headers=headers)
    assert deleted.status_code == 204
    assert (
        await client.get("/api/finance/bills", headers=headers, params={"include_inactive": "true"})
    ).json() == []


async def test_task_budget_surface(client, db, auth):
    headers, user_id = auth
    task = Task(
        user_id=user_id,
        title="Car servicing",
        status="confirmed",
        scheduled_date=date(2026, 11, 2),
    )
    db.add(task)
    await db.flush()

    empty = await client.get(f"/api/finance/tasks/{task.id}/budget", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["planned_minor"] is None
    assert empty.json()["actual_minor"] == 0

    planned = await client.put(
        f"/api/finance/tasks/{task.id}/budget",
        headers=headers,
        json={"planned_minor": 200_000},
    )
    assert planned.status_code == 200, planned.text
    assert planned.json()["planned_minor"] == 200_000
    assert planned.json()["variance_minor"] == -200_000
    assert "finance" in planned.headers.get("x-data-effects", "")

    logged = await _log(client, headers, task_id=task.id, my_share_minor=300_000)
    assert logged.status_code == 200
    read = (await client.get(f"/api/finance/tasks/{task.id}/budget", headers=headers)).json()
    assert read["actual_minor"] == 300_000
    assert read["variance_minor"] == 100_000
    assert len(read["linked_expenses"]) == 1

    cleared = await client.put(
        f"/api/finance/tasks/{task.id}/budget",
        headers=headers,
        json={"planned_minor": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["planned_minor"] is None

    missing = await client.get("/api/finance/tasks/not-a-task/budget", headers=headers)
    assert missing.status_code == 404


async def test_invalid_amounts_and_missing_auth_are_rejected(client, auth):
    headers, _ = auth

    bad_share = await _log(client, headers, amount_minor=100_000, my_share_minor=200_000)
    assert bad_share.status_code == 400

    unauthenticated = await client.get("/api/finance/overview")
    assert unauthenticated.status_code == 401


async def test_trends_endpoint_returns_series_and_heads(client, auth):
    headers, _ = auth
    # Trends are anchored to the user-local current month, so date the expense
    # today rather than pinning a calendar month that will age out.
    await _log(client, headers, occurred_on=date.today().isoformat())
    await _log(
        client,
        headers,
        occurred_on=date.today().isoformat(),
        amount_minor=500_000,
        my_share_minor=500_000,
        head="Shopping",
        one_off=True,
    )

    response = await client.get("/api/finance/trends", headers=headers, params={"months": 3})
    assert response.status_code == 200
    body = response.json()
    assert len(body["total"]) == 3
    # Descending by total, with the one-off part of each Head on the wire.
    assert [row["name"] for row in body["by_head"]] == ["Shopping", "Dining"]
    heads = {row["name"]: row for row in body["by_head"]}
    assert heads["Shopping"]["total_minor"] == 500_000
    assert heads["Shopping"]["one_off_minor"] == 500_000
    assert heads["Dining"]["one_off_minor"] == 0
    assert body["current_month_total_minor"] == 700_000
    assert body["current_month_one_off_minor"] == 500_000
