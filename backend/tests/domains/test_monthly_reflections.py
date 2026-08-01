from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.domains.monthly_reflections.models import MonthlyReflection


@pytest.fixture
async def auth_headers(client):
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "monthly@example.com",
            "password": "monthly-pass-123",  # pragma: allowlist secret
            "name": "Monthly",
        },
    )
    return {"Authorization": f"Bearer {response.json()['token']}"}


def make_reflection(user_id: str, month_start: date) -> MonthlyReflection:
    return MonthlyReflection(
        user_id=user_id,
        month_start=month_start,
        narrative="A concise monthly reflection.",
        reflection_question="What will matter next month?",
        push_level_used=2,
    )


async def test_monthly_reflection_is_unique_per_user_and_month(db, sample_user):
    db.add_all(
        [
            make_reflection(sample_user.id, date(2026, 7, 1)),
            make_reflection(sample_user.id, date(2026, 7, 1)),
        ]
    )

    with pytest.raises(IntegrityError):
        await db.flush()


async def test_monthly_history_is_scoped_and_newest_first(client, auth_headers, db):
    from app.core.auth.service import decode_token

    user_id = decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]
    other_auth = await client.post(
        "/api/auth/register",
        json={
            "email": "other@example.com",
            "password": "other-pass-123",  # pragma: allowlist secret
            "name": "Other",
        },
    )
    other_user_id = decode_token(other_auth.json()["token"])["sub"]
    db.add_all(
        [
            make_reflection(user_id, date(2026, 6, 1)),
            make_reflection(user_id, date(2026, 7, 1)),
            make_reflection(other_user_id, date(2026, 8, 1)),
        ]
    )
    await db.flush()

    response = await client.get("/api/monthly-reflections/history", headers=auth_headers)

    assert response.status_code == 200
    assert [row["month_start"] for row in response.json()] == ["2026-07-01", "2026-06-01"]


async def test_monthly_reflection_route_hides_another_users_record(client, auth_headers, db):
    from app.core.auth.service import decode_token

    other_auth = await client.post(
        "/api/auth/register",
        json={
            "email": "other@example.com",
            "password": "other-pass-123",  # pragma: allowlist secret
            "name": "Other",
        },
    )
    other_user_id = decode_token(other_auth.json()["token"])["sub"]
    db.add(make_reflection(other_user_id, date(2026, 7, 1)))
    await db.flush()

    response = await client.get("/api/monthly-reflections?month=2026-07-01", headers=auth_headers)

    assert response.status_code == 404
