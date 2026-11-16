"""Corrections teach payee rules (#357): ``POST /transactions/{id}/rule`` and its undo."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.domains.finance import service
from app.domains.finance.models import FinancePayeeRule, FinanceRuleUndo

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret


async def _auth(client, email: str) -> tuple[dict, str]:
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "name": "Rules"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


@pytest.fixture
async def auth(client):
    return await _auth(client, "rule-apply@example.com")


@pytest.fixture
def headers(auth):
    return auth[0]


async def _head(client, headers, name):
    response = await client.post("/api/finance/heads", headers=headers, json={"name": name})
    assert response.status_code == 200, response.text
    return response.json()["id"]


async def _row(client, headers, **payload):
    body = {"amount_minor": 50_000, "occurred_on": "2026-11-10"}
    body.update(payload)
    response = await client.post("/api/finance/transactions", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def _get(client, headers, row_id):
    return (await client.get(f"/api/finance/transactions/{row_id}", headers=headers)).json()


async def _teach(client, headers, row_id, **body):
    return await client.post(
        f"/api/finance/transactions/{row_id}/rule", headers=headers, json=body or None
    )


async def test_rule_is_created_from_the_row_and_reapplied_to_past_rows(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    source = await _row(client, headers, counterparty="Sri Sita Rama Fuels", head_id=fuel)
    past = await _row(
        client,
        headers,
        counterparty="SRI SITA RAMA FUELS PVT LTD",
        head_id=other,
        occurred_on="2025-01-03",
    )
    untouched = await _row(client, headers, counterparty="Zomato", head_id=other)

    response = await _teach(client, headers, source["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rule"]["match_key"] == "sri sita rama fuels"
    assert body["rule"]["head_id"] == fuel
    assert body["applied_count"] == 1
    assert body["undo_token"]

    reapplied = await _get(client, headers, past["id"])
    assert reapplied["head_id"] == fuel
    assert reapplied["user_edited"] is False  # automated, not an owner edit
    assert (await _get(client, headers, untouched["id"]))["head_id"] == other


async def test_user_edited_and_deleted_rows_are_left_alone(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    edited = await _row(client, headers, counterparty="Shell", head_id=other)
    await client.patch(
        f"/api/finance/transactions/{edited['id']}",
        headers=headers,
        json={"head_id": other, "title": "Mine"},
    )
    gone = await _row(client, headers, counterparty="Shell", head_id=other)
    await client.delete(f"/api/finance/transactions/{gone['id']}", headers=headers)

    body = (await _teach(client, headers, source["id"])).json()
    assert body["applied_count"] == 0
    assert (await _get(client, headers, edited["id"]))["head_id"] == other


async def test_merchant_is_the_fallback_key_and_no_key_is_a_400(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    row = await _row(client, headers, merchant="Indian Oil", head_id=fuel)
    assert (await _teach(client, headers, row["id"])).json()["rule"]["match_key"] == "indian oil"
    blank = await _row(client, headers, head_id=fuel)
    assert (await _teach(client, headers, blank["id"])).status_code == 400
    phone = await _row(client, headers, counterparty="9215676766", head_id=fuel)
    assert (await _teach(client, headers, phone["id"])).status_code == 400


async def test_existing_rule_is_updated_and_title_is_optional(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    first = await _row(client, headers, counterparty="Shell", head_id=other, tags=["x"])
    created = (await _teach(client, headers, first["id"])).json()
    second = await _row(client, headers, counterparty="Shell", head_id=fuel, title="Fuel at Shell")
    updated = (await _teach(client, headers, second["id"], fields=["head_id", "title"])).json()
    assert updated["rule"]["id"] == created["rule"]["id"]
    assert updated["rule"]["head_id"] == fuel
    assert updated["rule"]["title"] == "Fuel at Shell"
    assert created["rule"]["title"] is None
    assert len((await client.get("/api/finance/rules", headers=headers)).json()) == 1


async def test_needs_review_rows_stay_needs_review_but_fill_in(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    waiting = await _row(
        client,
        headers,
        counterparty="Shell",
        status="needs_review",
        review_question="Possible duplicate of ₹500 on 9 Nov?",
    )
    body = (await _teach(client, headers, source["id"])).json()
    assert body["applied_count"] == 1
    row = await _get(client, headers, waiting["id"])
    assert row["status"] == "needs_review"
    assert row["head_id"] == fuel


async def test_rule_never_moves_a_row_across_the_inflow_outflow_boundary(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    refund = await _row(client, headers, counterparty="Shell", direction="refund")
    income = await _row(client, headers, counterparty="Shell", direction="income")
    transfer = await _row(client, headers, counterparty="Shell", direction="transfer")
    await _teach(client, headers, source["id"])
    for row in (refund, income):
        after = await _get(client, headers, row["id"])
        assert after["direction"] == row["direction"]
        assert after["head_id"] == fuel  # head and tags still flow
    assert (await _get(client, headers, transfer["id"]))["direction"] == "expense"


async def test_rule_learns_only_what_was_corrected(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    source = await _row(
        client, headers, counterparty="Shell", head_id=fuel, tags=["car"], direction="expense"
    )
    past = await _row(client, headers, counterparty="Shell", head_id=other, direction="transfer")
    body = (await _teach(client, headers, source["id"], fields=["head_id"])).json()
    assert body["rule"]["head_id"] == fuel
    assert body["rule"]["direction"] is None
    assert body["rule"]["tags"] is None
    after = await _get(client, headers, past["id"])
    assert (after["head_id"], after["direction"]) == (fuel, "transfer")

    # An empty value never wipes what the rule already knows.
    bare = await _row(client, headers, counterparty="Shell", head_id=fuel)
    again = (await _teach(client, headers, bare["id"], fields=["head_id", "tags"])).json()
    assert again["rule"]["head_id"] == fuel
    assert again["rule"]["tags"] is None
    nothing = await _row(client, headers, counterparty="Nowhere")
    assert (await _teach(client, headers, nothing["id"], fields=["head_id"])).status_code == 400
    assert (await _teach(client, headers, bare["id"], fields=["nope"])).status_code == 422


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ("paytm.d92533186@pty", "paytm d92533186"),
        ("rajesh.k123@ybl", "rajesh k123"),
    ],
)
async def test_vpa_payees_are_normalised_exactly_once(client, auth, db, raw, key):
    headers, user_id = auth
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    source = await _row(client, headers, counterparty=raw, head_id=fuel)
    past = await _row(client, headers, counterparty=raw, head_id=other)
    first = await _teach(client, headers, source["id"])
    assert first.status_code == 200, first.text
    assert first.json()["rule"]["match_key"] == key
    assert first.json()["applied_count"] == 1
    assert (await _get(client, headers, past["id"]))["head_id"] == fuel
    assert (await service.find_payee_rule(db, user_id, raw)).id == first.json()["rule"]["id"]
    second = await _teach(client, headers, source["id"])
    assert second.status_code == 200, second.text
    assert second.json()["rule"]["id"] == first.json()["rule"]["id"]


async def test_two_vpa_payees_never_share_a_rule(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    one = await _row(client, headers, counterparty="rajesh.k123@ybl", head_id=fuel)
    two = await _row(client, headers, counterparty="rajesh.k456@ybl", head_id=other)
    await _teach(client, headers, one["id"])
    await _teach(client, headers, two["id"])
    assert len((await client.get("/api/finance/rules", headers=headers)).json()) == 2
    assert (await _get(client, headers, two["id"]))["head_id"] == other


async def test_undo_puts_back_a_split_after_a_type_change(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel, direction="transfer")
    split = await _row(
        client, headers, counterparty="Shell", amount_minor=100_000, my_share_minor=40_000
    )
    body = (await _teach(client, headers, source["id"])).json()
    moved = await _get(client, headers, split["id"])
    assert (moved["direction"], moved["my_share_minor"]) == ("transfer", 100_000)
    await client.post(f"/api/finance/rules/undo/{body['undo_token']}", headers=headers)
    back = await _get(client, headers, split["id"])
    assert (back["direction"], back["my_share_minor"]) == ("expense", 40_000)


async def test_undo_only_reverts_fields_that_still_hold_the_applied_value(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    third = await _head(client, headers, "Third Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    past = await _row(client, headers, counterparty="Shell", head_id=other, title="Old")
    first = (await _teach(client, headers, source["id"])).json()
    # A newer application moves the rule (and the row) on to another Head.
    newer = await _row(client, headers, counterparty="Shell", head_id=third)
    await _teach(client, headers, newer["id"])
    await client.post(f"/api/finance/rules/undo/{first['undo_token']}", headers=headers)
    kept = await _get(client, headers, past["id"])
    assert kept["head_id"] == third
    rules = (await client.get("/api/finance/rules", headers=headers)).json()
    assert [rule["head_id"] for rule in rules] == [third]


async def test_undo_restores_rows_and_removes_a_created_rule_once(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    past = await _row(
        client, headers, counterparty="Shell", head_id=other, tags=["old"], title="Old"
    )
    waiting = await _row(
        client, headers, counterparty="Shell", status="needs_review", review_question="?"
    )
    body = (await _teach(client, headers, source["id"])).json()
    assert body["applied_count"] == 2
    assert (await _get(client, headers, waiting["id"]))["head_id"] == fuel

    undo = await client.post(f"/api/finance/rules/undo/{body['undo_token']}", headers=headers)
    assert undo.status_code == 204, undo.text
    restored = await _get(client, headers, past["id"])
    assert (restored["head_id"], restored["tags"], restored["title"]) == (other, ["old"], "Old")
    back = await _get(client, headers, waiting["id"])
    assert back["status"] == "needs_review"
    assert back["head_id"] is None
    assert (await client.get("/api/finance/rules", headers=headers)).json() == []

    again = await client.post(f"/api/finance/rules/undo/{body['undo_token']}", headers=headers)
    assert again.status_code == 404


async def test_undo_restores_a_prior_rule_version(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    first = await _row(client, headers, counterparty="Shell", head_id=other)
    await _teach(client, headers, first["id"])
    second = await _row(client, headers, counterparty="Shell", head_id=fuel)
    body = (await _teach(client, headers, second["id"])).json()
    await client.post(f"/api/finance/rules/undo/{body['undo_token']}", headers=headers)
    rules = (await client.get("/api/finance/rules", headers=headers)).json()
    assert [rule["head_id"] for rule in rules] == [other]


async def test_undo_skips_rows_the_owner_edited_since(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    past = await _row(client, headers, counterparty="Shell", head_id=other)
    body = (await _teach(client, headers, source["id"])).json()
    await client.patch(
        f"/api/finance/transactions/{past['id']}", headers=headers, json={"title": "Mine"}
    )
    await client.post(f"/api/finance/rules/undo/{body['undo_token']}", headers=headers)
    assert (await _get(client, headers, past["id"]))["head_id"] == fuel


async def test_undo_is_owner_scoped_and_expires(client, headers, db):
    fuel = await _head(client, headers, "Fuel Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    body = (await _teach(client, headers, source["id"])).json()
    stranger, _ = await _auth(client, "rule-stranger@example.com")
    stolen = await client.post(f"/api/finance/rules/undo/{body['undo_token']}", headers=stranger)
    assert stolen.status_code == 404

    token = body["undo_token"]
    undo = (
        await db.execute(select(FinanceRuleUndo).where(FinanceRuleUndo.id == token))
    ).scalar_one()
    undo.expires_at = undo.expires_at - timedelta(hours=25)
    await db.commit()
    expired = await client.post(f"/api/finance/rules/undo/{token}", headers=headers)
    assert expired.status_code == 404
    assert (await client.get("/api/finance/rules", headers=headers)).json() != []


async def test_rule_endpoint_is_owner_scoped(client, headers):
    fuel = await _head(client, headers, "Fuel Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    stranger, _ = await _auth(client, "rule-stranger2@example.com")
    assert (await _teach(client, stranger, source["id"])).status_code == 404


async def test_deleting_a_rule_never_touches_past_rows(client, headers, db):
    fuel = await _head(client, headers, "Fuel Test")
    other = await _head(client, headers, "Misc Test")
    source = await _row(client, headers, counterparty="Shell", head_id=fuel)
    past = await _row(client, headers, counterparty="Shell", head_id=other)
    body = (await _teach(client, headers, source["id"])).json()
    assert (await _get(client, headers, past["id"]))["head_id"] == fuel
    await client.delete(f"/api/finance/rules/{body['rule']['id']}", headers=headers)
    assert (await _get(client, headers, past["id"]))["head_id"] == fuel
    assert (await db.execute(select(FinancePayeeRule))).scalars().all() == []


async def test_find_payee_rule_returns_everything_ingest_needs(client, auth, db):
    headers, user_id = auth
    fuel = await _head(client, headers, "Fuel Test")
    source = await _row(
        client, headers, counterparty="Shell", head_id=fuel, tags=["car"], direction="expense"
    )
    await _teach(client, headers, source["id"], fields=["head_id", "direction", "tags", "title"])
    rule = await service.find_payee_rule(db, user_id, "UPI/SHELL")
    assert rule is not None
    assert (rule.head_id, rule.direction, rule.tags) == (fuel, "expense", ["car"])
