"""Contract for the Health page read model and Pin/Hide (#555 T1, ADR-0061)."""

from datetime import date

from app.domains.health.access import grant_active_health_access
from app.domains.health.page import assemble
from app.domains.health.page.contract import BuiltCards, HealthCard, PageScope, TodayFigure


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


def _card(key: str, title: str, last: date, *, attention: bool = False) -> HealthCard:
    kind = "condition" if key.startswith("condition:") else key
    return HealthCard(
        key=key, kind=kind, title=title, last_activity=last, needs_attention=attention
    )


async def _fake_builder(db, scope: PageScope) -> BuiltCards:
    return BuiltCards(
        cards=[
            _card("weight", "Weight", date(2026, 12, 1)),
            _card("sleep", "Sleep", date(2026, 12, 2)),
            _card("condition:abc-123", "Lower-back pain", date(2026, 11, 20), attention=True),
        ],
        today=[TodayFigure(text=f"figure {n}") for n in range(6)],
        attention=[],
        resolved=[],
    )


async def test_new_owner_gets_day_one_and_empty_shape(client):
    headers, user_id = await _register(client, "page-new@example.com")
    response = await client.get("/api/health/page", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["owner_id"] == user_id
    assert body["is_owner"] is True
    assert body["day_one"] is True
    assert body["cards"] == [] and body["hidden"] == [] and body["needs_attention"] == []


async def test_pin_and_hide_persist_per_viewer(client, monkeypatch):
    monkeypatch.setattr(assemble, "CARD_BUILDERS", (_fake_builder,))
    headers, _ = await _register(client, "page-pin@example.com")

    pin = await client.put("/api/health/page/cards/weight", headers=headers, json={"pinned": True})
    assert pin.status_code == 204, pin.text
    assert "settings" in pin.headers.get("x-data-effects", "").split(",")
    hide = await client.put("/api/health/page/cards/sleep", headers=headers, json={"hidden": True})
    assert hide.status_code == 204

    body = (await client.get("/api/health/page", headers=headers)).json()
    keys = [card["key"] for card in body["cards"]]
    assert keys == ["weight", "condition:abc-123"]
    assert body["cards"][0]["pinned"] is True
    assert body["hidden"] == [{"key": "sleep", "title": "Sleep"}]
    assert len(body["today"]) == 4
    assert body["day_one"] is False

    show = await client.put("/api/health/page/cards/sleep", headers=headers, json={"hidden": False})
    assert show.status_code == 204
    body = (await client.get("/api/health/page", headers=headers)).json()
    assert "sleep" in [card["key"] for card in body["cards"]]
    assert body["hidden"] == []


async def test_card_key_is_validated(client):
    headers, _ = await _register(client, "page-key@example.com")
    response = await client.put(
        "/api/health/page/cards/DROP%20TABLE", headers=headers, json={"pinned": True}
    )
    assert response.status_code == 422


async def test_shared_viewer_needs_a_grant_and_gets_no_prompts(client, db):
    owner_headers, owner_id = await _register(client, "page-owner@example.com")
    member_headers, member_id = await _register(client, "page-member@example.com")

    denied = await client.get(
        "/api/health/page", headers=member_headers, params={"profile_user_id": owner_id}
    )
    assert denied.status_code == 404

    await grant_active_health_access(db, owner_id, member_id, "viewer")
    await db.commit()
    allowed = await client.get(
        "/api/health/page", headers=member_headers, params={"profile_user_id": owner_id}
    )
    assert allowed.status_code == 200, allowed.text
    body = allowed.json()
    assert body["owner_id"] == owner_id
    assert body["is_owner"] is False
    assert body["prompts"] == []


async def test_goal_measure_round_trips_and_is_validated(client):
    headers, _ = await _register(client, "page-goal@example.com")
    created = await client.post(
        "/api/goals",
        headers=headers,
        json={"name": "Get to 70 kg", "target_value": 70, "target_unit": "kg", "measure": "weight"},
    )
    assert created.status_code in (200, 201), created.text
    assert created.json()["measure"] == "weight"

    bad = await client.post(
        "/api/goals", headers=headers, json={"name": "Vague", "measure": "happiness"}
    )
    assert bad.status_code == 422
