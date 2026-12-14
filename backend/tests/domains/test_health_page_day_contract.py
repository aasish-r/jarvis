"""Contract for ``GET /api/health/page/day`` (#581 T1): the Day card's read and its week."""

from datetime import date, timedelta

from app.core.time import today as record_today
from app.health_page.day import week_of


async def _register(client, email: str) -> tuple[dict[str, str], str]:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": "pass", "name": email},  # pragma: allowlist secret
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


def test_week_of_today_ends_today():
    today = date(2026, 12, 14)
    week = week_of(today, today)
    assert week == [date(2026, 12, 8) + timedelta(days=n) for n in range(7)]


def test_week_of_a_day_in_this_week_is_this_week():
    today = date(2026, 12, 14)
    assert week_of(date(2026, 12, 8), today) == week_of(today, today)


def test_week_of_paging_back_keeps_the_strip_aligned_to_today():
    today = date(2026, 12, 14)
    week = week_of(date(2026, 12, 7), today)
    assert week[0] == date(2026, 12, 1)
    assert week[-1] == date(2026, 12, 7)
    # Seven days earlier than any day lands in the previous strip, never a shifted one.
    assert week_of(date(2026, 12, 12) - timedelta(days=7), today) == week


async def test_day_defaults_to_today_with_its_week(client, db):
    headers, user_id = await _register(client, "day-contract@example.com")
    today = await record_today(db, user_id)

    response = await client.get("/api/health/page/day", headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["owner_id"] == user_id
    assert body["date"] == today.isoformat()
    assert body["today"] == today.isoformat()
    assert [pill["date"] for pill in body["week"]] == [d.isoformat() for d in week_of(today, today)]
    assert set(body) >= {
        "kinds",
        "kcal",
        "protein_g",
        "sleep_minutes",
        "steps",
        "weight_kg",
        "episodes",
        "cycle_line",
    }


async def test_a_past_day_is_shown_in_its_own_week(client, db):
    headers, user_id = await _register(client, "day-past@example.com")
    today = await record_today(db, user_id)
    past = today - timedelta(days=9)

    response = await client.get(
        "/api/health/page/day", params={"day": past.isoformat()}, headers=headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date"] == past.isoformat()
    assert past.isoformat() in [pill["date"] for pill in body["week"]]


async def test_a_future_or_malformed_day_is_refused(client, db):
    headers, user_id = await _register(client, "day-future@example.com")
    today = await record_today(db, user_id)

    future = await client.get(
        "/api/health/page/day",
        params={"day": (today + timedelta(days=1)).isoformat()},
        headers=headers,
    )
    malformed = await client.get("/api/health/page/day", params={"day": "soon"}, headers=headers)

    assert future.status_code == 422
    assert malformed.status_code == 422


async def test_an_unshared_profile_is_not_found(client):
    headers, _ = await _register(client, "day-viewer@example.com")
    _, other_id = await _register(client, "day-other@example.com")

    response = await client.get(
        "/api/health/page/day", params={"profile_user_id": other_id}, headers=headers
    )

    assert response.status_code == 404
