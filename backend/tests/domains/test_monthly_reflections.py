from datetime import date
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.ai.schemas import MonthlyReflectionResult
from app.core.models import InputSource
from app.domains.audit.models import AiAuditLog
from app.domains.monthly_reflections.models import MonthlyReflection
from app.domains.monthly_reflections.service import generate_if_missing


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


async def test_generate_if_missing_returns_stored_month_without_calling_llm(
    db, sample_user, monkeypatch
):
    stored = make_reflection(sample_user.id, date(2026, 7, 1))
    db.add(stored)
    await db.flush()
    complete = AsyncMock()
    monkeypatch.setattr("app.ai.llm.LiteLLMClient.complete", complete)

    reflection = await generate_if_missing(db, sample_user.id, date(2026, 7, 1), "Sample")

    assert reflection.id == stored.id
    complete.assert_not_awaited()


async def test_generate_if_missing_persists_grounded_snapshot_and_audit(
    db, sample_user, monkeypatch
):
    db.add(
        InputSource(
            user_id=sample_user.id,
            type="journal",
            content="Made steady progress.",
            date=date(2026, 7, 20),
        )
    )
    complete = AsyncMock(
        return_value=MonthlyReflectionResult(
            narrative="July held steady effort.",
            reflection_question="What would you carry forward?",
        )
    )
    monkeypatch.setattr("app.ai.llm.LiteLLMClient.complete", complete)

    reflection = await generate_if_missing(db, sample_user.id, date(2026, 7, 1), "Sample")

    assert reflection.narrative == "July held steady effort."
    assert complete.await_count == 1
    audit = await db.scalar(
        select(AiAuditLog).where(
            AiAuditLog.user_id == sample_user.id, AiAuditLog.action_type == "monthly_reflection"
        )
    )
    assert audit is not None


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
