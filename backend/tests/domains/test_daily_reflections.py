from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.domains.daily_reflections.models import DailyReflection
from app.domains.daily_reflections.service import generate_if_missing
from app.domains.notifications.models import Notification


@pytest.fixture
async def auth_headers(client):
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "daily@example.com",
            "password": "daily-pass-123",  # pragma: allowlist secret
            "name": "Daily",
        },
    )
    return {"Authorization": f"Bearer {response.json()['token']}"}


def make_reflection(user_id: str, reflection_date: date) -> DailyReflection:
    return DailyReflection(
        user_id=user_id,
        date=reflection_date,
        narrative="A concise reflection.",
        reflection_question="What would help tomorrow?",
        push_level_used=2,
    )


async def test_daily_reflection_is_unique_per_user_and_date(db, sample_user):
    db.add_all(
        [
            make_reflection(sample_user.id, date(2026, 8, 2)),
            make_reflection(sample_user.id, date(2026, 8, 2)),
        ]
    )

    with pytest.raises(IntegrityError):
        await db.flush()


async def test_generate_daily_reflection_returns_existing_without_calling_llm(
    db, sample_user, monkeypatch
):
    existing = make_reflection(sample_user.id, date(2026, 8, 2))
    db.add(existing)
    await db.flush()
    complete = AsyncMock()
    monkeypatch.setattr("app.ai.llm.LiteLLMClient.complete", complete)

    result = await generate_if_missing(db, sample_user.id, date(2026, 8, 2), sample_user.name)

    assert result.id == existing.id
    complete.assert_not_awaited()


async def test_daily_reflections_route_returns_saved_reflection(client, auth_headers, db):
    from app.core.auth.service import decode_token

    user_id = decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]
    reflection = make_reflection(user_id, date(2026, 8, 2))
    db.add(reflection)
    await db.flush()

    response = await client.get("/api/daily-reflections?date=2026-08-02", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["id"] == reflection.id


async def test_daily_reflections_route_returns_404_when_absent(client, auth_headers):
    response = await client.get("/api/daily-reflections?date=2026-08-02", headers=auth_headers)

    assert response.status_code == 404


async def test_notification_read_state_is_nullable(db, sample_user):
    notification = Notification(
        user_id=sample_user.id,
        kind="weekly_reflection_ready",
        payload={"title": "Weekly reflection", "body": "Ready"},
        deep_link="/journal?date=2026-08-02",
        send_at=datetime.now(UTC),
        read_at=None,
    )
    db.add(notification)

    await db.flush()

    assert notification.read_at is None


def test_daily_reflections_migration_deduplicates_notifications(tmp_path):
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    database_path = tmp_path / "daily-reflections.db"
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    command.upgrade(config, "2026_07_30_whole_health_open_issues")

    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO notifications
                    (id, user_id, kind, payload, send_at, status, ref_id, created_at)
                VALUES
                    ('cancelled', 'user-1', 'daily_reflection', '{}', '2026-08-02', 'cancelled', 'ref-1', '2026-08-04'),
                    ('pending', 'user-1', 'daily_reflection', '{}', '2026-08-02', 'pending', 'ref-1', '2026-08-01'),
                    ('sent', 'user-1', 'daily_reflection', '{}', '2026-08-02', 'sent', 'ref-1', '2026-08-03')
                """
            )
        )

    command.upgrade(config, "head")

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT id, status FROM notifications WHERE ref_id = 'ref-1'")
        ).all()

    assert rows == [("pending", "pending")]
