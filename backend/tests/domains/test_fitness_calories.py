from datetime import date

import pytest

from app.domains.fitness.weight_service import get_current_weight_kg, upsert_weight


@pytest.fixture
async def user_id(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "c@e.com", "password": "p", "name": "C"},
    )
    return res.json()["user"]["id"]


async def test_get_current_weight_returns_none_when_no_logs(db, user_id):
    assert await get_current_weight_kg(db, user_id) is None


async def test_get_current_weight_returns_most_recent(db, user_id):
    await upsert_weight(db, user_id, 70.0, date(2026, 5, 1))
    await upsert_weight(db, user_id, 72.0, date(2026, 5, 10))
    await upsert_weight(db, user_id, 71.0, date(2026, 5, 5))
    assert await get_current_weight_kg(db, user_id) == 72.0
