import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_get_settings_creates_defaults(client, auth_headers):
    res = await client.get("/api/settings", headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["push_level"] == 3
    assert "enabled_widgets" not in data
    assert isinstance(data["rail_collapsed_by_page"], dict)


async def test_get_settings_idempotent(client, auth_headers):
    res1 = await client.get("/api/settings", headers=auth_headers)
    res2 = await client.get("/api/settings", headers=auth_headers)
    assert res1.json()["id"] == res2.json()["id"]


async def test_update_push_level(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 5},
    )
    assert res.status_code == 200
    assert res.json()["push_level"] == 5


async def test_update_settings_declares_settings_effect(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 4},
    )
    assert res.status_code == 200
    assert res.headers.get("x-data-effects") == "settings"


async def test_widgets_are_gone(client, auth_headers):
    """The backend Widgets and their settings field are removed (#578)."""
    assert (await client.get("/api/widgets", headers=auth_headers)).status_code == 404
    assert (await client.get("/api/widgets/yesterday", headers=auth_headers)).status_code == 404
    res = await client.patch(
        "/api/settings", headers=auth_headers, json={"enabled_widgets": ["patterns"]}
    )
    assert res.status_code == 200
    assert "enabled_widgets" not in res.json()


async def test_update_rail_collapsed(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"rail_collapsed_by_page": {"today": True, "journal": False}},
    )
    assert res.status_code == 200
    assert res.json()["rail_collapsed_by_page"]["today"] is True


async def test_partial_update_preserves_other_fields(client, auth_headers):
    await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 1},
    )
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"show_planner_setup": False},
    )
    assert res.json()["push_level"] == 1
    assert res.json()["show_planner_setup"] is False


async def test_push_level_validation(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"push_level": 6},
    )
    assert res.status_code == 422


async def test_settings_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "u1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "u2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.patch("/api/settings", headers=h1, json={"push_level": 1})
    await client.patch("/api/settings", headers=h2, json={"push_level": 5})

    s1 = await client.get("/api/settings", headers=h1)
    s2 = await client.get("/api/settings", headers=h2)
    assert s1.json()["push_level"] == 1
    assert s2.json()["push_level"] == 5


async def test_consent_defaults_are_conservative(client, auth_headers):
    res = await client.get("/api/settings", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["coach_sources"] == {
        "journal": True,
        "calendar_timetable": True,
        "activity_health": False,
        "cycle": False,
    }


async def test_consent_partial_update_only_flips_the_sent_family(client, auth_headers):
    await client.get("/api/settings", headers=auth_headers)

    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"coach_sources": {"activity_health": True}},
    )
    assert res.status_code == 200
    assert res.json()["coach_sources"] == {
        "journal": True,
        "calendar_timetable": True,
        "activity_health": True,
        "cycle": False,
    }

    # Turning cycle on then journal off keeps the earlier family and each change.
    await client.patch(
        "/api/settings", headers=auth_headers, json={"coach_sources": {"cycle": True}}
    )
    off = await client.patch(
        "/api/settings", headers=auth_headers, json={"coach_sources": {"journal": False}}
    )
    assert off.json()["coach_sources"] == {
        "journal": False,
        "calendar_timetable": True,
        "activity_health": True,
        "cycle": True,
    }


async def test_consent_update_is_visible_on_get(client, auth_headers):
    await client.patch(
        "/api/settings", headers=auth_headers, json={"coach_sources": {"cycle": True}}
    )

    res = await client.get("/api/settings", headers=auth_headers)
    assert res.json()["coach_sources"]["cycle"] is True


async def test_consent_rejects_unknown_family(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"coach_sources": {"sleep": False}},
    )
    assert res.status_code == 422


async def test_coach_methods_default_all_on(client, auth_headers):
    res = await client.get("/api/settings", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["coach_methods"] == {
        "anchor_if_then": True,
        "smallest_step": True,
        "obstacle_contrast": True,
        "coping_plan": True,
        "fresh_start": True,
    }


async def test_coach_methods_partial_update_only_flips_the_sent_method(client, auth_headers):
    await client.get("/api/settings", headers=auth_headers)

    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"coach_methods": {"fresh_start": False}},
    )
    assert res.status_code == 200
    assert res.json()["coach_methods"]["fresh_start"] is False
    assert res.json()["coach_methods"]["anchor_if_then"] is True

    # A later partial update keeps the earlier switch and flips only its own.
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"coach_methods": {"coping_plan": False}},
    )
    assert res.json()["coach_methods"]["fresh_start"] is False
    assert res.json()["coach_methods"]["coping_plan"] is False
    assert res.json()["coach_methods"]["smallest_step"] is True


async def test_coach_methods_survive_a_get(client, auth_headers):
    await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"coach_methods": {"anchor_if_then": False}},
    )

    res = await client.get("/api/settings", headers=auth_headers)

    assert res.json()["coach_methods"]["anchor_if_then"] is False


async def test_coach_methods_reject_unknown_method(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"coach_methods": {"hypnosis": True}},
    )
    assert res.status_code == 422


async def test_core_rules_cannot_be_stored_as_a_method_setting(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"coach_methods": {"core_rules": []}},
    )
    assert res.status_code == 422


async def test_surfaces_default_to_empty(client, auth_headers):
    res = await client.get("/api/settings", headers=auth_headers)
    assert res.json()["surfaces"] == {"home": [], "health": []}


async def test_surfaces_round_trip_and_survive_a_second_read(client, auth_headers):
    home = [[{"view_id": "fitness.weight_trend", "props": {}}]]
    res = await client.patch(
        "/api/settings", headers=auth_headers, json={"surfaces": {"home": home}}
    )
    assert res.status_code == 200
    assert res.json()["surfaces"] == {"home": home, "health": []}

    again = await client.get("/api/settings", headers=auth_headers)
    assert again.json()["surfaces"]["home"] == home


async def test_patching_one_surface_keeps_the_other(client, auth_headers):
    weight = [[{"view_id": "fitness.weight_trend", "props": {}}]]
    await client.patch("/api/settings", headers=auth_headers, json={"surfaces": {"health": weight}})
    cal = [[{"view_id": "planner.dayCalendar", "props": {}}]]
    res = await client.patch(
        "/api/settings", headers=auth_headers, json={"surfaces": {"home": cal}}
    )
    assert res.json()["surfaces"] == {"home": cal, "health": weight}


async def test_a_view_outside_the_allowlist_is_rejected(client, auth_headers):
    res = await client.patch(
        "/api/settings",
        headers=auth_headers,
        json={"surfaces": {"home": [[{"view_id": "money.spend_by_category", "props": {}}]]}},
    )
    assert res.status_code == 422


async def test_an_empty_screen_is_not_stored(client, auth_headers):
    keep = [{"view_id": "tasks.whiteboard", "props": {}}]
    res = await client.patch(
        "/api/settings", headers=auth_headers, json={"surfaces": {"home": [[], keep]}}
    )
    assert res.json()["surfaces"]["home"] == [keep]


async def test_home_screens_for_device_token(client, auth_headers, db):
    from tests.test_conversation import _device_headers, _pair_device

    me = await client.get("/api/auth/me", headers=auth_headers)
    token, _ = await _pair_device(client, me.json()["id"])
    empty = await client.get("/api/settings/home-screens", headers=_device_headers(token))
    assert empty.status_code == 200
    assert empty.json() == {"screens": []}

    home = [
        [{"view_id": "fitness.weight_trend", "props": {}}],
        [{"view_id": "planner.dayCalendar", "props": {"date": "2026-12-13"}}],
    ]
    await client.patch("/api/settings", headers=auth_headers, json={"surfaces": {"home": home}})
    res = await client.get("/api/settings/home-screens", headers=_device_headers(token))
    assert res.status_code == 200
    screens = res.json()["screens"]
    assert len(screens) == 2
    first = screens[0][0]
    assert first["view_id"] == "fitness.weight_trend"
    assert first["props"] == {}
    assert first["summary"]["title"] == "Weight trend"
    assert first["summary"]["actions"][-1]["kind"] == "open"
    assert screens[1][0]["props"] == {"date": "2026-12-13"}


async def test_home_screens_rejects_bad_token(client):
    res = await client.get("/api/settings/home-screens", headers={"Authorization": "Bearer nope"})
    assert res.status_code == 401
