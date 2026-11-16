"""The richer ledger over REST (#352): the shape the Money screen codes against.

Covers the contract in spec #350: titles/tags/places/counterparty on rows, the
user-edited marker, the new list filters and ordering, the month cash flow
(Spent · Invested · Came in · Moved), evidence headers, investment accounts,
discovered accounts, payee rules and the fifteen default Heads.
"""

from datetime import date, datetime

import pytest

from app.domains.finance import service
from app.domains.finance.capture.crypto import encrypt_secret
from app.domains.finance.capture.evidence import gmail_message_url
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceGmailConnection,
    FinanceSourceRecord,
)
from app.domains.finance.models import DEFAULT_HEADS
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
    return await _auth(client, "ledger@example.com")


async def _post(client, headers, **payload):
    body = {"amount_minor": 100_000, "occurred_on": "2026-11-10"}
    body.update(payload)
    response = await client.post("/api/finance/transactions", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def _account(client, headers, **payload):
    body = {"name": "HDFC", "kind": "bank", "balance_minor": 0}
    body.update(payload)
    response = await client.post("/api/finance/accounts", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_default_heads_are_the_fifteen_in_the_contract(client, auth):
    headers, _ = auth
    heads = (await client.get("/api/finance/heads", headers=headers)).json()
    assert [head["name"] for head in heads] == list(DEFAULT_HEADS)
    assert list(DEFAULT_HEADS) == [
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


async def test_rows_carry_title_tags_place_counterparty_and_review(client, auth):
    headers, _ = auth
    created = await _post(
        client,
        headers,
        title="Fuel at Sri Sita Rama Fuels",
        tags=["Car", "Vizag Trip", "car"],
        place="visakhapatnam",
        counterparty="Sri Sita Rama Fuels",
        merchant="SRI SITA RAMA FUELS",
        head="Fuel",
        status="needs_review",
        review_question="Is ₹1,000 at Sri Sita Rama Fuels fuel?",
        review_options=[
            {"label": "Yes, Fuel", "patch": {"head": "Fuel"}},
            {"label": "It's Car", "patch": {"head": "Car", "tags": ["car"]}},
        ],
    )
    assert created["title"] == "Fuel at Sri Sita Rama Fuels"
    assert created["tags"] == ["car", "vizag-trip"]
    assert created["place"] == "Visakhapatnam"
    assert created["counterparty"] == "Sri Sita Rama Fuels"
    assert created["counter_account_id"] is None
    assert created["review_question"] == "Is ₹1,000 at Sri Sita Rama Fuels fuel?"
    # A patch is stored with only the keys it sets, so the client can send it verbatim.
    assert created["review_options"][1] == {
        "label": "It's Car",
        "patch": {"head": "Car", "tags": ["car"]},
    }
    assert created["user_edited"] is False
    assert created["evidence_count"] == 0

    fetched = (
        await client.get(f"/api/finance/transactions/{created['id']}", headers=headers)
    ).json()
    assert fetched["tags"] == ["car", "vizag-trip"]

    # Answering the question is PATCH(option.patch + status=posted): it posts the
    # row and claims it for the owner. The question stays stored (the UI shows it
    # only while the row needs review) so an undo can restore the row exactly.
    answered = await client.patch(
        f"/api/finance/transactions/{created['id']}",
        headers=headers,
        json={**created["review_options"][1]["patch"], "status": "posted"},
    )
    assert answered.status_code == 200, answered.text
    body = answered.json()
    assert body["status"] == "posted"
    assert body["head_name"] == "Car"
    assert body["user_edited"] is True
    assert body["review_question"] == created["review_question"]
    assert body["review_options"] == created["review_options"]
    assert "finance" in answered.headers.get("x-data-effects", "")


async def test_answering_a_review_then_undoing_round_trips_a_split_expense(client, auth):
    headers, _ = auth
    question = "Is ₹6,000 to Rajesh K yours?"
    options = [
        {"label": "Moved to my account", "patch": {"direction": "transfer"}},
        {"label": "Spent on dining", "patch": {"head": "Dining"}},
    ]
    created = await _post(
        client,
        headers,
        amount_minor=600_000,
        my_share_minor=200_000,
        status="needs_review",
        review_question=question,
        review_options=options,
    )
    assert created["user_edited"] is False
    url = f"/api/finance/transactions/{created['id']}"

    answered = (
        await client.patch(url, headers=headers, json={**options[0]["patch"], "status": "posted"})
    ).json()
    assert answered["status"] == "posted"
    assert answered["direction"] == "transfer"
    assert answered["my_share_minor"] == 600_000  # a transfer is never split

    # Undo: the client re-sends the row's prior review state and fields.
    undo = await client.patch(
        url,
        headers=headers,
        json={
            "status": created["status"],
            "direction": created["direction"],
            "my_share_minor": created["my_share_minor"],
            "review_question": created["review_question"],
            "review_options": created["review_options"],
        },
    )
    assert undo.status_code == 200, undo.text
    restored = undo.json()
    for field in ("status", "direction", "amount_minor", "my_share_minor"):
        assert restored[field] == created[field], field
    assert restored["review_question"] == question
    assert restored["review_options"] == options
    month = (
        await client.get("/api/finance/month", headers=headers, params={"month": "2026-11"})
    ).json()
    assert month["needs_review_count"] == 1

    # Review state alone never claims a row.
    fresh = await _post(client, headers, status="needs_review", review_question="Yours?")
    reasked = (
        await client.patch(
            f"/api/finance/transactions/{fresh['id']}",
            headers=headers,
            json={"review_question": "Still yours?", "review_options": []},
        )
    ).json()
    assert reasked["review_question"] == "Still yours?"
    assert reasked["user_edited"] is False
    bad = await client.patch(
        f"/api/finance/transactions/{fresh['id']}",
        headers=headers,
        json={"review_options": [{"label": "x", "patch": {"direction": "gift"}}]},
    )
    assert bad.status_code == 400


async def test_a_review_option_patch_is_validated(client, auth):
    headers, _ = auth
    response = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={
            "amount_minor": 100,
            "review_options": [{"label": "Bad", "patch": {"direction": "gift"}}],
        },
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    "patch",
    [
        {"amount_minor": 1},
        {"my_share_minor": 1},
        {"occurred_on": "2026-11-01"},
        {"account_id": "x"},
        {"external_ref": "x"},
        {"task_id": "x"},
        {"status": "posted"},
        {"review_question": "x"},
        {"review_options": []},
        {"note": "x"},
        {"merchant": "x"},
    ],
)
async def test_a_review_answer_can_only_reclassify_the_row(client, auth, patch):
    headers, _ = auth
    response = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={"amount_minor": 100, "review_options": [{"label": "Tap", "patch": patch}]},
    )
    assert response.status_code == 400, patch


async def test_a_review_answer_names_only_existing_heads_and_own_accounts(client, auth):
    headers, _ = auth
    allowed = await _post(
        client,
        headers,
        review_options=[
            {
                "label": "Fuel, one-off",
                "patch": {
                    "head": "fuel",
                    "direction": "expense",
                    "title": "Fuel",
                    "tags": ["car"],
                    "counterparty": "HP",
                    "place": "Pune",
                    "one_off": True,
                },
            }
        ],
    )
    assert allowed["review_options"][0]["patch"]["one_off"] is True

    unknown_head = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={
            "amount_minor": 100,
            "review_options": [{"label": "Pets", "patch": {"head": "Pets"}}],
        },
    )
    assert unknown_head.status_code == 400
    heads = (await client.get("/api/finance/heads", headers=headers)).json()
    assert "Pets" not in {head["name"] for head in heads}  # a tap never invents a Head

    other_headers, _ = await _auth(client, "review-other@example.com")
    theirs = await _account(client, other_headers, name="Theirs")
    their_head = (await client.get("/api/finance/heads", headers=other_headers)).json()[0]
    for patch in ({"counter_account_id": theirs["id"]}, {"head_id": their_head["id"]}):
        response = await client.post(
            "/api/finance/transactions",
            headers=headers,
            json={"amount_minor": 100, "review_options": [{"label": "x", "patch": patch}]},
        )
        assert response.status_code == 400, patch


async def test_only_a_changed_value_claims_the_row(client, auth, db):
    headers, user_id = auth
    created = await _post(
        client, headers, direction="expense", head="Fuel", title="Fuel", status="needs_review"
    )
    url = f"/api/finance/transactions/{created['id']}"

    async def patch(body):
        response = await client.patch(url, headers=headers, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    # Answering with the type and Head the row already has confirms it only.
    answered = await patch({"direction": "expense", "head": "Fuel", "status": "posted"})
    assert answered["user_edited"] is False
    assert (await patch({"title": "Fuel"}))["user_edited"] is False
    # A note, a place, a counterparty or a task link is not a claim either.
    task = Task(user_id=user_id, title="Road trip", status="confirmed")
    db.add(task)
    await db.commit()
    for body in ({"note": "with Ravi"}, {"place": "Pune"}, {"task_id": task.id}):
        assert (await patch(body))["user_edited"] is False, body
    # A changed title, Head, tags, type, total or share is.
    for body in (
        {"title": "Petrol"},
        {"head": "Car"},
        {"tags": ["car"]},
        {"direction": "transfer"},
        {"amount_minor": 50_000},
        {"my_share_minor": 10_000},
    ):
        fresh = await _post(client, headers, amount_minor=60_000, direction="expense")
        response = await client.patch(
            f"/api/finance/transactions/{fresh['id']}", headers=headers, json=body
        )
        assert response.json()["user_edited"] is True, body


async def test_accepting_a_guess_as_is_does_not_claim_the_row(client, auth):
    headers, _ = auth
    created = await _post(client, headers, status="needs_review", review_question="Yours?")
    accepted = (
        await client.patch(
            f"/api/finance/transactions/{created['id']}",
            headers=headers,
            json={"status": "posted"},
        )
    ).json()
    assert accepted["status"] == "posted"
    assert accepted["user_edited"] is False
    assert accepted["review_question"] == "Yours?"

    edited = (
        await client.patch(
            f"/api/finance/transactions/{created['id']}",
            headers=headers,
            json={"title": "Lunch", "tags": ["Work Lunch"]},
        )
    ).json()
    assert edited["user_edited"] is True
    assert edited["title"] == "Lunch"
    assert edited["tags"] == ["work-lunch"]


async def test_list_filters_by_tag_needs_review_month_and_investment(client, auth):
    headers, _ = auth
    fuel = await _post(client, headers, tags=["car"], occurred_on="2026-11-03")
    await _post(client, headers, tags=["car-wash"], occurred_on="2026-11-04")
    review = await _post(client, headers, status="needs_review", occurred_on="2026-11-05")
    sip = await _post(
        client,
        headers,
        direction="investment",
        counterparty="Zerodha",
        occurred_on="2026-11-05",
    )
    october = await _post(client, headers, tags=["car"], occurred_on="2026-10-30")

    def ids(response):
        assert response.status_code == 200, response.text
        return [row["id"] for row in response.json()["transactions"]]

    by_tag = await client.get("/api/finance/transactions", headers=headers, params={"tag": "car"})
    assert ids(by_tag) == [fuel["id"], october["id"]]
    # The filter tag is normalised the same way stored tags are.
    assert ids(
        await client.get("/api/finance/transactions", headers=headers, params={"tag": "Car"})
    ) == [fuel["id"], october["id"]]

    assert ids(
        await client.get(
            "/api/finance/transactions", headers=headers, params={"needs_review": "true"}
        )
    ) == [review["id"]]

    november = await client.get(
        "/api/finance/transactions", headers=headers, params={"month": "2026-11"}
    )
    assert october["id"] not in ids(november)
    assert len(ids(november)) == 4

    invested = await client.get(
        "/api/finance/transactions", headers=headers, params={"direction": "investment"}
    )
    assert ids(invested) == [sip["id"]]
    # An investment never counts toward the list's net spend.
    assert invested.json()["total_minor"] == 0

    for bad in ("gift", "expense,gift", ","):
        response = await client.get(
            "/api/finance/transactions", headers=headers, params={"direction": bad}
        )
        assert response.status_code == 400, bad
    assert (
        await client.get("/api/finance/transactions", headers=headers, params={"month": "2026-13"})
    ).status_code == 400


async def test_list_filters_by_no_head_and_a_list_of_types(client, auth):
    headers, _ = auth
    unsorted = await _post(client, headers, occurred_on="2026-11-03")
    fuel = await _post(client, headers, head="Fuel", occurred_on="2026-11-04")
    refund = await _post(
        client, headers, direction="refund", amount_minor=20_000, occurred_on="2026-11-05"
    )
    await _post(client, headers, direction="transfer", occurred_on="2026-11-06")
    await _post(client, headers, direction="investment", occurred_on="2026-11-07")

    def ids(response):
        assert response.status_code == 200, response.text
        return [row["id"] for row in response.json()["transactions"]]

    # The "Not sorted yet" bar: rows with no Head, whatever their type.
    no_head = await client.get(
        "/api/finance/transactions",
        headers=headers,
        params={"head_id": "none", "direction": "expense,refund"},
    )
    assert ids(no_head) == [refund["id"], unsorted["id"]]
    assert no_head.json()["total_minor"] == 100_000 - 20_000

    # The Spending chip: expenses and refunds together, nothing else.
    spending = await client.get(
        "/api/finance/transactions", headers=headers, params={"direction": "expense, refund"}
    )
    assert ids(spending) == [refund["id"], fuel["id"], unsorted["id"]]
    assert spending.json()["total_count"] == 3

    by_head = await client.get(
        "/api/finance/transactions", headers=headers, params={"head_id": fuel["head_id"]}
    )
    assert ids(by_head) == [fuel["id"]]


async def test_list_orders_by_day_then_newest_first(client, auth):
    headers, _ = auth
    first = await _post(client, headers, occurred_on="2026-11-10", title="first")
    second = await _post(client, headers, occurred_on="2026-11-10", title="second")
    third = await _post(client, headers, occurred_on="2026-11-10", title="third")
    older = await _post(client, headers, occurred_on="2026-11-09", title="older")
    listing = (await client.get("/api/finance/transactions", headers=headers)).json()
    assert [row["id"] for row in listing["transactions"]] == [
        third["id"],
        second["id"],
        first["id"],
        older["id"],
    ]


async def test_search_reaches_titles_and_counterparties(client, auth):
    headers, _ = auth
    titled = await _post(client, headers, title="Swiggy · Paradise biryani, 2 items")
    paid = await _post(client, headers, counterparty="Rajesh K", direction="transfer")
    for query, expected in (("biryani", titled["id"]), ("rajesh", paid["id"])):
        listing = (
            await client.get("/api/finance/transactions", headers=headers, params={"q": query})
        ).json()
        assert [row["id"] for row in listing["transactions"]] == [expected]


async def test_month_cash_flow_separates_spent_invested_income_and_moved(client, auth, db):
    headers, user_id = auth
    bank = await _account(client, headers)
    savings = await _account(client, headers, name="ICICI")
    dining = await _post(
        client,
        headers,
        amount_minor=600_000,
        my_share_minor=200_000,
        head="Dining",
        tags=["vizag-trip"],
        occurred_on="2026-11-11",
    )
    await _post(
        client,
        headers,
        amount_minor=300_000,
        head="Travel",
        tags=["vizag-trip"],
        occurred_on="2026-11-15",
    )
    await _post(
        client,
        headers,
        amount_minor=50_000,
        direction="refund",
        head="Travel",
        occurred_on="2026-11-16",
    )
    await _post(client, headers, amount_minor=40_000, occurred_on="2026-11-02")
    await _post(
        client,
        headers,
        amount_minor=1_000_000,
        direction="investment",
        counterparty="Zerodha",
        occurred_on="2026-11-05",
    )
    await _post(
        client,
        headers,
        amount_minor=500_000,
        direction="investment",
        counterparty="Groww",
        occurred_on="2026-11-06",
    )
    await _post(
        client,
        headers,
        amount_minor=250_000,
        direction="investment",
        counterparty="Zerodha",
        occurred_on="2026-11-20",
    )
    await _post(
        client, headers, amount_minor=15_000_000, direction="income", occurred_on="2026-11-01"
    )
    await _post(
        client,
        headers,
        amount_minor=5_000_000,
        direction="transfer",
        account_id=bank["id"],
        counter_account_id=savings["id"],
        occurred_on="2026-11-03",
    )
    # Unanswered rows count in no figure until answered, whatever their guess.
    await _post(
        client, headers, amount_minor=7_000, status="needs_review", occurred_on="2026-11-04"
    )
    await _post(
        client,
        headers,
        amount_minor=30_000,
        direction="investment",
        counterparty="Zerodha",
        status="needs_review",
        occurred_on="2026-11-04",
    )
    # Outside the month and deleted rows never count.
    await _post(client, headers, amount_minor=999_999, occurred_on="2026-10-31")
    gone = await _post(client, headers, amount_minor=888_888, occurred_on="2026-11-12")
    await client.delete(f"/api/finance/transactions/{gone['id']}", headers=headers)

    response = await client.get("/api/finance/month", headers=headers, params={"month": "2026-11"})
    assert response.status_code == 200, response.text
    month = response.json()
    assert month["month"] == "2026-11"
    assert month["currency"] == "INR"
    # 2,000 (my share) + 3,000 − 500 refund + 400 = 4,900.
    assert month["spent_minor"] == 490_000
    assert month["invested_minor"] == 1_750_000
    assert month["income_minor"] == 15_000_000
    assert month["moved_minor"] == 5_000_000
    assert month["needs_review_count"] == 2
    assert month["needs_review_minor"] == 37_000
    assert month["invested_by_platform"] == [
        {"platform": "Zerodha", "amount_minor": 1_250_000},
        {"platform": "Groww", "amount_minor": 500_000},
    ]
    by_head = {row["name"]: row["spent_minor"] for row in month["by_head"]}
    assert by_head == {"Travel": 250_000, "Dining": 200_000, "Not sorted yet": 40_000}
    assert month["by_head"][0]["name"] == "Travel"
    assert month["top_tags"] == [
        {
            "tag": "vizag-trip",
            "spent_minor": 500_000,
            "first_on": "2026-11-11",
            "last_on": "2026-11-15",
        }
    ]
    assert dining["head_id"] in {row["head_id"] for row in month["by_head"]}

    # Trends and the overview's month spend agree with Spent: investments,
    # income and transfers never count.
    trends = await service.trends(db, user_id, as_of=date(2026, 11, 16))
    assert trends.current_month_total_minor == 490_000
    assert sum(row.total_minor for row in trends.by_head) == 490_000
    overview = (
        await client.get("/api/finance/overview", headers=headers, params={"as_of": "2026-11-16"})
    ).json()
    assert overview["month"]["total_minor"] == 490_000


async def test_month_defaults_to_the_owner_local_month(client, auth, monkeypatch):
    headers, _ = auth

    async def fake_today(db, user_id):
        return date(2026, 11, 16)

    monkeypatch.setattr(service, "today", fake_today)
    await _post(client, headers, amount_minor=12_300, occurred_on="2026-11-02")
    month = (await client.get("/api/finance/month", headers=headers)).json()
    assert month["month"] == "2026-11"
    assert month["spent_minor"] == 12_300
    assert (
        await client.get("/api/finance/month", headers=headers, params={"month": "Nov"})
    ).status_code == 422


async def test_investment_accounts_and_discovered_accounts(client, auth, db):
    headers, user_id = auth
    bank = await _account(client, headers, balance_minor=5_000_000)
    platform = await _account(
        client, headers, name="Zerodha", kind="investment", balance_minor=9_000_000
    )
    assert platform["kind"] == "investment"
    assert bank["discovered"] is False
    assert bank["balance_as_of"] is not None  # a stated balance is as of now

    # Evidence discovery (an automated caller) creates a discovered account.
    found = await service.create_account(
        db,
        user_id,
        {
            "name": "ICICI ••4321",
            "kind": "bank",
            "last4": "4321",
            "discovered": True,
            "balance_minor": 120_000,
            "balance_as_of": datetime(2026, 11, 15, 9, 30),
        },
    )
    await db.commit()
    listing = (await client.get("/api/finance/accounts", headers=headers)).json()
    discovered = next(row for row in listing if row["id"] == found.id)
    assert discovered["discovered"] is True
    assert discovered["balance_as_of"].startswith("2026-11-15T09:30")

    # Any owner PATCH confirms it; a typed balance is as of now.
    confirmed = await client.patch(
        f"/api/finance/accounts/{found.id}",
        headers=headers,
        json={"name": "ICICI salary", "balance_minor": 150_000},
    )
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["discovered"] is False
    assert body["name"] == "ICICI salary"
    assert body["balance_as_of"] is not None
    assert body["balance_as_of"] > "2026-11-15T09:30"

    # The explicit confirmation needs nothing else.
    again = await service.create_account(
        db, user_id, {"name": "Card", "kind": "credit_card", "discovered": True}
    )
    await db.commit()
    ok = await client.patch(
        f"/api/finance/accounts/{again.id}", headers=headers, json={"discovered": False}
    )
    assert ok.json()["discovered"] is False

    # An investment platform is never money on hand.
    overview = (await client.get("/api/finance/overview", headers=headers)).json()
    assert overview["components"]["money_on_hand_minor"] == 5_000_000 + 150_000


async def test_counter_account_must_be_the_owners_and_differ(client, auth):
    headers, _ = auth
    bank = await _account(client, headers)
    other_headers, _ = await _auth(client, "other-ledger@example.com")
    foreign = await _account(client, other_headers, name="Theirs")

    response = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={
            "amount_minor": 100,
            "direction": "transfer",
            "account_id": bank["id"],
            "counter_account_id": foreign["id"],
        },
    )
    assert response.status_code == 400
    same = await client.post(
        "/api/finance/transactions",
        headers=headers,
        json={
            "amount_minor": 100,
            "direction": "transfer",
            "account_id": bank["id"],
            "counter_account_id": bank["id"],
        },
    )
    assert same.status_code == 400


async def test_evidence_lists_source_headers_without_bodies(client, auth, db):
    headers, user_id = auth
    card = await _account(client, headers, name="Infinia", kind="credit_card")
    booked = await _post(client, headers, account_id=card["id"])
    transaction = await service.get_transaction(db, user_id, booked["id"])
    transaction.source = "gmail"
    transaction.external_ref = "msg-1"
    alert = FinanceSourceRecord(
        user_id=user_id,
        source="gmail",
        external_message_id="msg-1",
        sender="alerts@hdfcbank.net",
        subject="You spent Rs 1,000",
        received_at=datetime(2026, 11, 10, 8, 0),
        raw_body_encrypted=b"secret-body",
        parse_note="Card ••1234 debit",
    )
    receipt = FinanceSourceRecord(
        user_id=user_id,
        source="gmail",
        external_message_id="msg-2",
        sender="noreply@swiggy.in",
        subject="Your order",
        received_at=datetime(2026, 11, 10, 8, 5),
        raw_body_encrypted=b"another-secret",
    )
    db.add_all([alert, receipt])
    await db.flush()
    db.add_all(
        [
            FinanceCaptureCandidate(
                user_id=user_id,
                source="gmail",
                source_record_id=alert.id,
                status="auto_posted",
                kind="expense",
                account_id=card["id"],
                transaction_id=booked["id"],
            ),
            FinanceCaptureCandidate(
                user_id=user_id,
                source="gmail",
                source_record_id=receipt.id,
                status="merged",
                kind="expense",
                transaction_id=booked["id"],
            ),
        ]
    )
    await db.commit()

    response = await client.get(
        f"/api/finance/transactions/{booked['id']}/evidence", headers=headers
    )
    assert response.status_code == 200, response.text
    evidence = response.json()
    assert [row["id"] for row in evidence] == [alert.id, receipt.id]
    assert evidence[0] == {
        "id": alert.id,
        "source": "gmail",
        "kind": "card_alert",
        "sender": "alerts@hdfcbank.net",
        "subject": "You spent Rs 1,000",
        "received_at": "2026-11-10T08:00:00",
        "summary": "Card ••1234 debit",
        "url": None,
    }
    assert evidence[1]["kind"] == "other"
    assert "secret" not in response.text

    row = (await client.get(f"/api/finance/transactions/{booked['id']}", headers=headers)).json()
    assert row["evidence_count"] == 2

    other_headers, _ = await _auth(client, "nosy@example.com")
    assert (
        await client.get(
            f"/api/finance/transactions/{booked['id']}/evidence", headers=other_headers
        )
    ).status_code == 404

    manual = await _post(client, headers)
    assert (
        await client.get(f"/api/finance/transactions/{manual['id']}/evidence", headers=headers)
    ).json() == []

    # Connected mailbox: each leg links to its own message; another owner's
    # connection never leaks into this owner's links.
    _, other_id = await _auth(client, "mailbox@example.com")
    for owner, address in ((user_id, "money+a@example.com"), (other_id, "intruder@example.com")):
        db.add(
            FinanceGmailConnection(
                user_id=owner,
                email=address,
                refresh_token_encrypted=encrypt_secret("t"),
                scopes="s",
            )
        )
    await db.commit()
    linked = (
        await client.get(f"/api/finance/transactions/{booked['id']}/evidence", headers=headers)
    ).json()
    assert [row["url"] for row in linked] == [
        "https://mail.google.com/mail/?authuser=money%2Ba%40example.com#all/msg-1",
        "https://mail.google.com/mail/?authuser=money%2Ba%40example.com#all/msg-2",
    ]


def test_gmail_message_url_escapes_and_refuses_without_a_mailbox():
    assert (
        gmail_message_url("gmail", "a b@example.com", "18c/x#1")
        == "https://mail.google.com/mail/?authuser=a%20b%40example.com#all/18c%2Fx%231"
    )
    assert gmail_message_url("gmail", None, "m1") is None
    assert gmail_message_url("gmail", "", "m1") is None
    assert gmail_message_url("manual", "a@example.com", "m1") is None
    assert gmail_message_url("gmail", "a@example.com", "") is None


async def test_payee_rules_crud_is_owner_scoped_and_normalised(client, auth, db):
    headers, user_id = auth
    heads = (await client.get("/api/finance/heads", headers=headers)).json()
    dining = next(head for head in heads if head["name"] == "Dining")

    created = await client.post(
        "/api/finance/rules",
        headers=headers,
        json={
            "match_key": "RAZ*Swiggy Bangalore",
            "head_id": dining["id"],
            "tags": ["Food Delivery"],
            "title": "Swiggy order",
        },
    )
    assert created.status_code == 200, created.text
    rule = created.json()
    assert rule["match_key"] == "swiggy"
    assert rule["label"] == "RAZ*Swiggy Bangalore"
    assert rule["head_id"] == dining["id"]
    assert rule["direction"] is None
    assert rule["tags"] == ["food-delivery"]
    assert rule["title"] == "Swiggy order"
    assert "finance" in created.headers.get("x-data-effects", "")
    # The ingest-side lookup reaches the same rule from any spelling of the payee.
    found = await service.find_payee_rule(db, user_id, "PYU*SWIGGY HYDERABAD")
    assert found is not None and found.id == rule["id"]
    assert await service.find_payee_rule(db, user_id, "Swiggy Instamart") is None

    # A second spelling of the same payee is the same rule.
    duplicate = await client.post(
        "/api/finance/rules", headers=headers, json={"match_key": "swiggy@okhdfc"}
    )
    assert duplicate.status_code == 400
    noise = await client.post(
        "/api/finance/rules", headers=headers, json={"match_key": "9215676766"}
    )
    assert noise.status_code == 400
    bad_head = await client.post(
        "/api/finance/rules", headers=headers, json={"match_key": "Zomato", "head_id": "nope"}
    )
    assert bad_head.status_code == 400

    zerodha = (
        await client.post(
            "/api/finance/rules",
            headers=headers,
            json={
                "match_key": "Zerodha Broking Ltd",
                "label": "Zerodha",
                "direction": "investment",
            },
        )
    ).json()
    assert zerodha["match_key"] == "zerodha broking"
    assert zerodha["direction"] == "investment"

    listing = (await client.get("/api/finance/rules", headers=headers)).json()
    assert [row["id"] for row in listing] == [rule["id"], zerodha["id"]]

    patched = await client.patch(
        f"/api/finance/rules/{rule['id']}",
        headers=headers,
        json={"direction": "expense", "tags": None, "label": "Swiggy"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["direction"] == "expense"
    assert patched.json()["tags"] is None
    assert patched.json()["label"] == "Swiggy"
    clash = await client.patch(
        f"/api/finance/rules/{rule['id']}",
        headers=headers,
        json={"match_key": "ZERODHA BROKING PVT LTD"},
    )
    assert clash.status_code == 400

    other_headers, _ = await _auth(client, "rules-other@example.com")
    assert (await client.get("/api/finance/rules", headers=other_headers)).json() == []
    assert (
        await client.patch(
            f"/api/finance/rules/{rule['id']}", headers=other_headers, json={"label": "x"}
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/finance/rules/{rule['id']}", headers=other_headers)
    ).status_code == 404
    # The same payee key is free for another owner.
    assert (
        await client.post("/api/finance/rules", headers=other_headers, json={"match_key": "Swiggy"})
    ).status_code == 200

    deleted = await client.delete(f"/api/finance/rules/{rule['id']}", headers=headers)
    assert deleted.status_code == 204
    assert [
        row["id"] for row in (await client.get("/api/finance/rules", headers=headers)).json()
    ] == [zerodha["id"]]


async def test_a_rule_race_on_one_key_is_a_400_not_a_500(client, auth, monkeypatch):
    headers, _ = auth
    first = await client.post("/api/finance/rules", headers=headers, json={"match_key": "Swiggy"})
    assert first.status_code == 200

    # A second writer that raced past the friendly pre-check hits the unique
    # constraint; it must surface as a clean 400 and leave the session usable.
    async def skip_precheck(db, user_id, raw, *, exclude_id=None):
        return service.payee_match_key(raw)

    monkeypatch.setattr(service, "_rule_key", skip_precheck)
    raced = await client.post(
        "/api/finance/rules", headers=headers, json={"match_key": "swiggy@okhdfc"}
    )
    assert raced.status_code == 400
    assert "already exists" in raced.json()["detail"]
    zomato = await client.post("/api/finance/rules", headers=headers, json={"match_key": "Zomato"})
    assert zomato.status_code == 200
    clash = await client.patch(
        f"/api/finance/rules/{zomato.json()['id']}", headers=headers, json={"match_key": "Swiggy"}
    )
    assert clash.status_code == 400
    assert len((await client.get("/api/finance/rules", headers=headers)).json()) == 2


async def test_list_total_leaves_out_unanswered_rows_unless_asked(client, auth):
    headers, _ = auth
    await _post(client, headers, amount_minor=10_000)
    await _post(client, headers, amount_minor=7_000, status="needs_review")

    listing = (await client.get("/api/finance/transactions", headers=headers)).json()
    assert listing["total_count"] == 2
    assert listing["total_minor"] == 10_000  # agrees with the month's Spent
    month = (
        await client.get("/api/finance/month", headers=headers, params={"month": "2026-11"})
    ).json()
    assert month["spent_minor"] == listing["total_minor"]
    for params in ({"needs_review": "true"}, {"status": "needs_review"}):
        waiting = (
            await client.get("/api/finance/transactions", headers=headers, params=params)
        ).json()
        assert waiting["total_minor"] == 7_000, params


async def test_invested_by_platform_groups_spellings_of_one_platform(client, auth):
    headers, _ = auth
    for amount, platform in (
        (100_000, "Zerodha Broking"),
        (200_000, "ZERODHA BROKING LTD"),
        (300_000, "Zerodha Broking"),
        (50_000, "Groww"),
    ):
        await _post(
            client, headers, amount_minor=amount, direction="investment", counterparty=platform
        )
    month = (
        await client.get("/api/finance/month", headers=headers, params={"month": "2026-11"})
    ).json()
    assert month["invested_by_platform"] == [
        {"platform": "Zerodha Broking", "amount_minor": 600_000},
        {"platform": "Groww", "amount_minor": 50_000},
    ]


async def test_archiving_a_discovered_account_does_not_confirm_it(client, auth, db):
    headers, user_id = auth
    found = await service.create_account(
        db, user_id, {"name": "Old card", "kind": "credit_card", "discovered": True}
    )
    await db.commit()
    assert found.balance_as_of is None  # no balance stated, nothing to stamp
    archived = await client.patch(
        f"/api/finance/accounts/{found.id}", headers=headers, json={"is_archived": True}
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["discovered"] is True
    assert archived.json()["is_archived"] is True

    plain = await client.post(
        "/api/finance/accounts", headers=headers, json={"name": "Cash box", "kind": "bank"}
    )
    assert plain.json()["balance_as_of"] is None
