import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "ch@e.com", "password": "p", "name": "C"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


async def test_weight_chart_empty(client, auth_headers):
    r = await client.get("/api/fitness/weight?window=30d", headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == {"window": "30d", "points": []}


async def test_weight_chart_30d_with_ma7(client, auth_headers):
    for i in range(8):
        await client.post(
            "/api/fitness/weight",
            headers=auth_headers,
            json={"weight_kg": 80.0 - i * 0.1, "date": f"2026-05-{i + 1:02d}"},
        )
    r = await client.get("/api/fitness/weight?window=30d", headers=auth_headers)
    pts = r.json()["points"]
    assert pts[0]["ma7"] is None
    assert pts[7]["ma7"] is not None


async def test_weight_chart_1y_downsamples_to_weekly(client, auth_headers):
    r = await client.get("/api/fitness/weight?window=1y", headers=auth_headers)
    assert r.json()["window"] == "1y"


async def test_kcal_chart_window(client, auth_headers):
    r = await client.get("/api/fitness/kcal?window=7d", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["window"] == "7d"
    assert "points" in body


async def test_heatmap_returns_12_weeks(client, auth_headers):
    r = await client.get("/api/fitness/workouts/heatmap?weeks=12", headers=auth_headers)
    assert r.status_code == 200
    assert len(r.json()["weeks"]) == 12


async def test_heatmap_iso_week_is_yyyy_www_string(client, auth_headers):
    """iso_week must be a YYYY-Www string (ISO 8601), not a bare int week number,
    so the frontend HeatmapWeek.iso_week type matches and labels render correctly."""
    import re

    r = await client.get("/api/fitness/workouts/heatmap?weeks=4", headers=auth_headers)
    assert r.status_code == 200
    weeks = r.json()["weeks"]
    assert len(weeks) == 4
    for w in weeks:
        assert isinstance(w["iso_week"], str)
        assert re.fullmatch(r"\d{4}-W\d{2}", w["iso_week"]), w["iso_week"]
