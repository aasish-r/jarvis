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
    assert len(heads) == 15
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
    # A card balance is not a card bill (#558): this card has no statement, so no bill.
    assert payload["components"]["card_dues_minor"] == 0
    assert payload["components"]["buffer_minor"] == 1_000_000
    assert payload["available_minor"] == 4_000_000
    assert payload["after_salary"]["available_minor"] is None  # no salary seen yet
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
    # A fixed future date keeps the assertion independent of when CI runs.
    future = date(2030, 1, 15)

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


async def test_yearly_bill_with_a_payee_key_and_the_suggestions_route(client, auth):
    headers, _ = auth

    created = await client.post(
        "/api/finance/bills",
        headers=headers,
        json={
            "name": "Prime",
            "amount_minor": 149_900,
            "due_on": "2030-03-01",
            "recurrence": "yearly",
            "payee_match_key": "Amazon Prime",
        },
    )
    assert created.status_code == 200, created.text
    bill = created.json()
    assert (bill["recurrence"], bill["payee_match_key"], bill["paid_on"]) == (
        "yearly",
        "amazon prime",
        None,
    )
    assert (bill["renewal_prompt"], bill["benefit_rule"]) == ("on", None)

    generic = await client.post(
        "/api/finance/bills",
        headers=headers,
        json={"name": "X", "amount_minor": 1, "due_on": "2030-03-01", "payee_match_key": "12"},
    )
    assert generic.status_code == 400

    # A static path: it must not be read as a bill id.
    suggestions = await client.get("/api/finance/bills/suggestions", headers=headers)
    assert suggestions.status_code == 200
    assert suggestions.json() == []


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


async def test_trends_endpoint_returns_series_and_heads(client, auth, monkeypatch):
    # Freeze the user-local clock instead of relying on the day CI runs.
    from app.domains.finance import service as finance_service

    async def fixed_today(db, user_id):
        return date(2026, 10, 30)

    monkeypatch.setattr(finance_service, "today", fixed_today)
    headers, _ = auth
    await _log(client, headers, occurred_on="2026-10-26")
    # The one-off must land on the frozen clock's day too; a real `date.today()`
    # drops it out of the window as soon as CI runs in the next month.
    await _log(
        client,
        headers,
        occurred_on="2026-10-30",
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


# --- Trends follow the feed filter (#516) -----------------------------------


@pytest.fixture
async def filtered_trends(client, auth, monkeypatch):
    """Two months (Sep, Oct 2026) of mixed rows under a frozen clock."""
    from app.domains.finance import service as finance_service

    async def fixed_today(db, user_id):
        return date(2026, 10, 30)

    monkeypatch.setattr(finance_service, "today", fixed_today)
    headers, _ = auth
    account_a = await _create_account(client, headers, name="Account A")
    rows = [
        # Split Expense: only My share (200_000) counts.
        dict(
            occurred_on="2026-09-10",
            amount_minor=600_000,
            my_share_minor=200_000,
            head="Dining",
            merchant="Toit",
            tags=["date-night"],
        ),
        dict(
            occurred_on="2026-09-15",
            amount_minor=50_000,
            direction="refund",
            head="Dining",
            merchant="Amazon",
        ),
        dict(
            occurred_on="2026-10-05",
            amount_minor=300_000,
            head="Shopping",
            merchant="Ikea",
            one_off=True,
            tags=["gift"],
            account_id=account_a["id"],
        ),
        dict(
            occurred_on="2026-10-08",
            amount_minor=100_000,
            head="Dining",
            merchant="Toit",
        ),
        # Unanswered: never counted.
        dict(
            occurred_on="2026-10-12",
            amount_minor=999_000,
            head="Dining",
            merchant="Mystery",
            status="needs_review",
        ),
        # Not spending.
        dict(
            occurred_on="2026-10-20",
            amount_minor=400_000,
            direction="investment",
            merchant="Fund",
        ),
        dict(
            occurred_on="2026-10-22",
            amount_minor=70_000,
            head=None,
            merchant="Corner shop",
            account_id=account_a["id"],
        ),
    ]
    for row in rows:
        row.setdefault("my_share_minor", row["amount_minor"])
        created = await _log(client, headers, **row)
        assert created.status_code == 200, created.text
    return headers


async def _trends(client, headers, **params):
    params.setdefault("months", 2)
    response = await client.get("/api/finance/trends", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _series(body):
    return [month["total_minor"] for month in body["total"]]


async def test_trends_unfiltered_counts_my_share_refunds_and_skips_review(client, filtered_trends):
    body = await _trends(client, filtered_trends)
    assert [month["month"] for month in body["total"]] == ["2026-09", "2026-10"]
    assert _series(body) == [150_000, 470_000]
    assert body["current_month_total_minor"] == 470_000


async def test_trends_head_filter_scopes_series_and_by_head(client, filtered_trends):
    body = await _trends(
        client, filtered_trends, head_id=await _head_id(client, filtered_trends, "Dining")
    )
    assert _series(body) == [150_000, 100_000]
    assert [row["name"] for row in body["by_head"]] == ["Dining"]
    assert body["current_month_total_minor"] == 100_000


async def _head_id(client, headers, name):
    heads = (await client.get("/api/finance/heads", headers=headers)).json()
    return next(head["id"] for head in heads if head["name"] == name)


async def test_trends_head_none_selects_rows_without_a_head(client, filtered_trends):
    body = await _trends(client, filtered_trends, head_id="none")
    assert _series(body) == [0, 70_000]
    assert [row["name"] for row in body["by_head"]] == ["Not sorted yet"]


async def test_trends_tag_filter(client, filtered_trends):
    body = await _trends(client, filtered_trends, tag="gift")
    assert _series(body) == [0, 300_000]
    assert body["current_month_one_off_minor"] == 300_000


async def test_trends_account_filter(client, filtered_trends):
    # Fetch the account Id the fixture created.
    accounts = (await client.get("/api/finance/accounts", headers=filtered_trends)).json()
    account = next(row for row in accounts if row["name"] == "Account A")
    body = await _trends(client, filtered_trends, account_id=account["id"])
    assert _series(body) == [0, 370_000]


async def test_trends_direction_filter_intersects_with_spending(client, filtered_trends):
    refunds = await _trends(client, filtered_trends, direction="refund")
    assert _series(refunds) == [-50_000, 0]
    both = await _trends(client, filtered_trends, direction="expense,refund")
    assert _series(both) == [150_000, 470_000]
    investments = await _trends(client, filtered_trends, direction="investment")
    assert _series(investments) == [0, 0]
    assert investments["by_head"] == []


async def test_trends_one_off_filter(client, filtered_trends):
    one_off = await _trends(client, filtered_trends, one_off="true")
    assert _series(one_off) == [0, 300_000]
    regular = await _trends(client, filtered_trends, one_off="false")
    assert _series(regular) == [150_000, 170_000]


async def test_trends_text_query_filter(client, filtered_trends):
    body = await _trends(client, filtered_trends, q="toit")
    assert _series(body) == [200_000, 100_000]


async def test_trends_months_bounds_and_bad_direction(client, filtered_trends):
    for months in (0, 25):
        response = await client.get(
            "/api/finance/trends", headers=filtered_trends, params={"months": months}
        )
        assert response.status_code == 422
    ok = await client.get("/api/finance/trends", headers=filtered_trends, params={"months": 24})
    assert ok.status_code == 200
    assert len(ok.json()["total"]) == 24
    bad = await client.get(
        "/api/finance/trends", headers=filtered_trends, params={"direction": "bogus"}
    )
    assert bad.status_code == 400


@pytest.mark.parametrize("filters", [{}, {"tag": "date-night"}, {"direction": "refund"}])
async def test_trends_month_totals_match_the_feed_total(client, filtered_trends, filters):
    body = await _trends(client, filtered_trends, **filters)
    for month in body["total"]:
        feed = (
            await client.get(
                "/api/finance/transactions",
                headers=filtered_trends,
                params={"month": month["month"], **filters},
            )
        ).json()
        assert month["total_minor"] == feed["total_minor"], month["month"]


# --- Review remediation regressions (#326) -----------------------------------


async def test_patch_that_does_not_mention_amounts_preserves_my_share(client, auth):
    headers, _ = auth
    created = (await _log(client, headers)).json()
    assert created["my_share_minor"] == 200_000

    patched = await client.patch(
        f"/api/finance/transactions/{created['id']}",
        headers=headers,
        json={"merchant": "Shell"},
    )

    assert patched.status_code == 200, patched.text
    assert patched.json()["amount_minor"] == 600_000
    assert patched.json()["my_share_minor"] == 200_000


async def test_head_list_ids_are_usable_and_new_heads_append(client, auth):
    headers, _ = auth
    heads = (await client.get("/api/finance/heads", headers=headers)).json()
    assert len(heads) == 15

    created = await _log(client, headers, head_id=heads[0]["id"], head=None)
    assert created.status_code == 200, created.text
    assert created.json()["head_id"] == heads[0]["id"]

    added = await client.post("/api/finance/heads", headers=headers, json={"name": "Taxes"})
    assert added.status_code == 200
    assert added.json()["sort_order"] > max(head["sort_order"] for head in heads)


async def test_explicit_nulls_on_non_nullable_patch_fields_are_400(client, auth):
    headers, _ = auth
    account = (await _create_account(client, headers)).copy()
    bad_account = await client.patch(
        f"/api/finance/accounts/{account['id']}", headers=headers, json={"name": None}
    )
    assert bad_account.status_code == 400

    bill = (
        await client.post(
            "/api/finance/bills",
            headers=headers,
            json={"name": "Netflix", "amount_minor": 64900, "due_on": "2030-01-15"},
        )
    ).json()
    bad_bill = await client.patch(
        f"/api/finance/bills/{bill['id']}", headers=headers, json={"name": None}
    )
    assert bad_bill.status_code == 400
    bad_active = await client.patch(
        f"/api/finance/bills/{bill['id']}", headers=headers, json={"is_active": None}
    )
    assert bad_active.status_code == 400


async def test_transaction_totals_span_the_filter_not_the_page(client, auth):
    headers, _ = auth
    for amount in (100_000, 200_000, 300_000):
        created = await _log(client, headers, amount_minor=amount, my_share_minor=amount)
        assert created.status_code == 200

    listing = (
        await client.get("/api/finance/transactions", headers=headers, params={"limit": 2})
    ).json()

    assert listing["count"] == 2  # the page
    assert listing["total_count"] == 3  # the filter
    assert listing["total_minor"] == 600_000


async def test_transaction_status_and_direction_filters(client, auth):
    headers, _ = auth
    review = await _log(
        client,
        headers,
        merchant="Unsorted",
        head=None,
        head_id=None,
        status="needs_review",
    )
    assert review.status_code == 200, review.text
    await _log(client, headers, merchant="Posted")
    refund = await _log(
        client, headers, merchant="Refund", amount_minor=100_000, my_share_minor=100_000
    )
    assert refund.status_code == 200
    patched = await client.patch(
        f"/api/finance/transactions/{refund.json()['id']}",
        headers=headers,
        json={"direction": "refund"},
    )
    assert patched.status_code == 200

    needs_review = (
        await client.get(
            "/api/finance/transactions",
            headers=headers,
            params={"status": "needs_review"},
        )
    ).json()
    assert needs_review["total_count"] == 1
    assert needs_review["transactions"][0]["merchant"] == "Unsorted"

    refunds = (
        await client.get(
            "/api/finance/transactions",
            headers=headers,
            params={"direction": "refund"},
        )
    ).json()
    assert refunds["total_count"] == 1
    assert refunds["transactions"][0]["merchant"] == "Refund"


async def test_transaction_partial_patch_null_columns_are_400(client, auth):
    headers, _ = auth
    created = (await _log(client, headers)).json()

    for patch in ({"amount_minor": None}, {"my_share_minor": None}, {"direction": None}):
        response = await client.patch(
            f"/api/finance/transactions/{created['id']}", headers=headers, json=patch
        )
        assert response.status_code == 400, patch

    account = await _create_account(client, headers)
    response = await client.patch(
        f"/api/finance/accounts/{account['id']}",
        headers=headers,
        json={"is_archived": None},
    )
    assert response.status_code == 400


async def test_settings_home_city_override_and_inferred_placeholder(client, auth):
    headers, _ = auth
    for day in range(1, 5):
        created = await client.post(
            "/api/finance/transactions",
            headers=headers,
            json={
                "occurred_on": f"2026-11-0{day}",
                "amount_minor": 10_000,
                "direction": "expense",
                "merchant": "Cafe",
                "place": "Secunderabad",
            },
        )
        assert created.status_code in (200, 201)
    settings = (await client.get("/api/finance/settings", headers=headers)).json()
    assert settings["home_city"] is None
    assert settings["inferred_home_city"] == "Hyderabad"
    saved = await client.put("/api/finance/settings", headers=headers, json={"home_city": "Vizag"})
    assert saved.json()["home_city"] == "Visakhapatnam"
    cleared = await client.put("/api/finance/settings", headers=headers, json={"home_city": ""})
    assert cleared.json()["home_city"] is None


# --- Cashback (#527) ----------------------------------------------------------


async def test_cashback_is_read_flipped_and_cleared_by_retyping(client, auth):
    headers, _ = auth
    refund = (
        await client.post(
            "/api/finance/transactions",
            headers=headers,
            json={"amount_minor": 25_000, "direction": "refund", "occurred_on": "2026-10-26"},
        )
    ).json()
    assert refund["cashback"] is False

    flipped = await client.patch(
        f"/api/finance/transactions/{refund['id']}", headers=headers, json={"cashback": True}
    )
    assert flipped.status_code == 200, flipped.text
    assert flipped.json()["cashback"] is True
    listed = await client.get("/api/finance/transactions", headers=headers)
    assert [row["cashback"] for row in listed.json()["transactions"]] == [True]

    retyped = await client.patch(
        f"/api/finance/transactions/{refund['id']}", headers=headers, json={"direction": "expense"}
    )
    assert retyped.status_code == 200, retyped.text
    assert retyped.json()["cashback"] is False


async def test_a_new_refund_can_be_logged_as_cashback(client, auth):
    headers, _ = auth
    created = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={"amount_minor": 5_000, "direction": "refund", "cashback": True},
    )
    assert created.status_code == 200, created.text
    assert created.json()["cashback"] is True
    rejected = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={"amount_minor": 5_000, "direction": "expense", "cashback": True},
    )
    assert rejected.status_code == 400


async def test_only_a_refund_can_be_cashback(client, auth):
    headers, _ = auth
    expense = (await _log(client, headers)).json()
    rejected = await client.patch(
        f"/api/finance/transactions/{expense['id']}", headers=headers, json={"cashback": True}
    )
    assert rejected.status_code == 400
    assert "refund" in rejected.json()["detail"].lower()
    both = await client.patch(
        f"/api/finance/transactions/{expense['id']}",
        headers=headers,
        json={"cashback": True, "direction": "refund"},
    )
    assert both.status_code == 200 and both.json()["cashback"] is True
