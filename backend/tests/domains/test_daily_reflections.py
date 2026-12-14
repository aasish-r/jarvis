from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.ai.coaching_digest import generate_daily_with_digest
from app.ai.schemas import DailyReflectionResult
from app.domains.coaching.digest_models import CoachingDigestItem
from app.domains.daily_reflections.models import DailyReflection
from app.domains.daily_reflections.service import generate_if_missing
from app.domains.notifications.models import Notification
from tests.migration_db import upgrade_cached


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


def make_reflection(
    user_id: str, reflection_date: date, *, digest_items: list[dict] | None = None
) -> DailyReflection:
    return DailyReflection(
        user_id=user_id,
        date=reflection_date,
        narrative="A concise reflection.",
        reflection_question="What would help tomorrow?",
        push_level_used=2,
        digest_items=digest_items or [],
    )


class _StubLLM:
    """Capture the prompt a daily summary would send and return a valid result."""

    def __init__(self) -> None:
        self.system_prompt: str | None = None
        self.user_message: str | None = None

    async def complete(self, prompt, response_model=None, system_prompt=None, temperature=None):
        self.user_message = prompt
        self.system_prompt = system_prompt
        return DailyReflectionResult(
            narrative="A grounded day.",
            reflection_question="What would help tomorrow?",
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
    upgrade_cached(config, "2026_07_30_whole_health_open_issues")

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


async def test_daily_reflection_persists_digest_items(db, sample_user):
    digest_items = [
        {
            "id": "item-1",
            "kind": "missed_reason_mix",
            "statement": "4 of your last 8 misses say the week was too heavy.",
            "question": "Want to shrink next week?",
            "status": "pending",
            "carried_from": None,
            "answer_reason": None,
        }
    ]

    reflection = await generate_if_missing(
        db,
        sample_user.id,
        date(2026, 8, 3),
        sample_user.name,
        digest_items=digest_items,
        llm=_StubLLM(),
    )

    assert reflection.digest_items == digest_items


async def test_daily_reflection_route_serializes_digest_items(client, auth_headers, db):
    from app.core.auth.service import decode_token

    user_id = decode_token(auth_headers["Authorization"].removeprefix("Bearer "))["sub"]
    digest_items = [
        {
            "id": "item-1",
            "kind": "missed_reason_mix",
            "statement": "4 of your last 8 misses say the week was too heavy.",
            "question": "Want to shrink next week?",
            "status": "answered",
            "carried_from": "2026-08-02",
            "answer_reason": "capacity",
        }
    ]
    db.add(make_reflection(user_id, date(2026, 8, 3), digest_items=digest_items))
    await db.flush()

    response = await client.get("/api/daily-reflections?date=2026-08-03", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["digest_items"] == digest_items


async def test_daily_summary_prompt_receives_the_digest_and_forbids_inventing(db, sample_user):
    day = date(2026, 8, 3)
    item = CoachingDigestItem(
        user_id=sample_user.id,
        day=day,
        kind="missed_reason_mix",
        ref_type="",
        ref_id="",
        statement="4 of your last 8 misses say the week was too heavy.",
        question="Want to shrink next week?",
        status="pending",
    )
    db.add(item)
    await db.flush()
    llm = _StubLLM()

    reflection = await generate_daily_with_digest(
        db, sample_user.id, day, sample_user.name, llm=llm
    )

    assert llm.user_message is not None
    assert llm.system_prompt is not None
    assert item.statement in llm.user_message
    assert "must never invent" in llm.system_prompt
    assert "never say the user promised" in llm.system_prompt.lower()
    assert [entry["statement"] for entry in reflection.digest_items] == [item.statement]


async def test_daily_summary_narrates_exactly_the_digest_the_api_returns(client, auth_headers, db):
    """Journal prompts and tapped or retired rows stay out of the reflection (#549)."""
    from sqlalchemy import select

    from app.core.models import User

    user = await db.scalar(select(User).where(User.email == "daily@example.com"))
    day = date(2026, 8, 3)

    def item(kind: str, **fields) -> CoachingDigestItem:
        values = dict(
            user_id=user.id,
            day=day,
            kind=kind,
            ref_type="",
            ref_id="",
            statement=f"{kind} statement",
            question=f"{kind} question?",
            status="pending",
        )
        values.update(fields)
        return CoachingDigestItem(**values)

    db.add_all(
        [
            item("coach_open"),
            item("coach_answered", status="answered"),
            item("coach_tapped", status="accepted"),
            item("coach_retired", status="retired"),
            item("journal_question", source="journal", ref_type="journal", statement=""),
        ]
    )
    await db.flush()
    llm = _StubLLM()

    reflection = await generate_daily_with_digest(db, user.id, day, user.name, llm=llm)
    digest = await client.get(f"/api/coaching/digest?date={day.isoformat()}", headers=auth_headers)

    api_ids = [i["id"] for i in digest.json()["items"]]
    assert sorted(api_ids) == sorted(i["id"] for i in reflection.digest_items)
    assert {i["kind"] for i in reflection.digest_items} == {"coach_open", "coach_answered"}
    assert "journal_question question?" not in llm.user_message
    assert "coach_tapped statement" not in llm.user_message
