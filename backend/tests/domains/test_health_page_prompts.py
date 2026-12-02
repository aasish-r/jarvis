from datetime import datetime, timedelta

import pytest

from app.core.auth.service import create_token
from app.core.time import today as local_today
from app.domains.goals.models import Goal
from app.domains.health.models import HealthIssue, HealthOccurrence
from app.domains.health_connect.models import HealthConnectSync
from app.domains.settings.service import record_health_tip_shown
from app.health_page.prompts import reply_tip


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _prompts(client, user_id: str) -> list[dict]:
    response = await client.get("/api/health/page", headers=_headers(user_id))
    assert response.status_code == 200
    return response.json()["prompts"]


def _tips(prompts: list[dict]) -> list[str]:
    return [p["tip_key"] for p in prompts if p["kind"] == "tip"]


@pytest.mark.asyncio
async def test_a_new_owner_gets_one_tip_and_at_most_three_prompts(client, sample_user):
    prompts = await _prompts(client, sample_user.id)

    assert len(prompts) <= 3
    assert _tips(prompts) == ["health_connect"]


@pytest.mark.asyncio
async def test_a_tip_is_not_shown_on_two_visits_in_a_row_and_returns_later(client, db, sample_user):
    today = await local_today(db, sample_user.id)
    # Yesterday's visit showed the Health Connect tip.
    await record_health_tip_shown(db, sample_user.id, "health_connect", str(today - timedelta(1)))
    await record_health_tip_shown(db, sample_user.id, "_visit", str(today - timedelta(1)))

    first = _tips(await _prompts(client, sample_user.id))
    # A same-day revisit keeps what the day showed.
    again = _tips(await _prompts(client, sample_user.id))

    assert first == ["health_goal"]
    assert again == ["health_goal"]

    # The next day's visit would follow one that showed health_goal, not this tip.
    await record_health_tip_shown(db, sample_user.id, "health_connect", str(today - timedelta(2)))
    await record_health_tip_shown(db, sample_user.id, "health_goal", str(today - timedelta(1)))
    await record_health_tip_shown(db, sample_user.id, "_visit", str(today - timedelta(1)))
    assert _tips(await _prompts(client, sample_user.id)) == ["health_connect"]


@pytest.mark.asyncio
async def test_a_tip_retires_once_its_capability_has_been_used(client, db, sample_user):
    db.add(HealthConnectSync(user_id=sample_user.id, connected_at=datetime(2026, 1, 1)))
    db.add(Goal(user_id=sample_user.id, name="Lose weight", category="health", measure="weight"))
    await db.flush()

    assert _tips(await _prompts(client, sample_user.id)) == []


@pytest.mark.asyncio
async def test_the_report_tip_waits_for_an_episode_and_follows_the_first_one(
    client, db, sample_user
):
    assert "episode_report" not in _tips(await _prompts(client, sample_user.id))

    issue = HealthIssue(
        user_id=sample_user.id,
        domain="physical",
        display_name="Migraine",
        normalized_name="migraine",
        primary_category="neurological",
    )
    db.add(issue)
    await db.flush()
    db.add(
        HealthOccurrence(
            user_id=sample_user.id,
            issue_id=issue.id,
            start_date=await local_today(db, sample_user.id),
            source_type="direct",
        )
    )
    await db.flush()
    await record_health_tip_shown(db, sample_user.id, "health_connect", "2020-01-01")
    await record_health_tip_shown(db, sample_user.id, "_visit", "2020-01-02")

    assert _tips(await _prompts(client, sample_user.id)) == ["health_connect"]
    # Only a related logging write carries a reply tip; no weigh-ins, no goal tip.
    assert await reply_tip(db, sample_user.id, "health.summary") is None
    assert await reply_tip(db, sample_user.id, "fitness.log_weight") is None
    # The first episode the Assistant logs carries the report tip (#555 T10).
    assert await reply_tip(db, sample_user.id, "health.log_episode") == (
        "Drop in a report or photo to keep it with an episode"
    )


@pytest.mark.asyncio
async def test_a_shared_viewer_gets_no_prompts(client, db, sample_user):
    from app.core.models import User
    from app.domains.health.models import HealthProfileAccess

    other = User(email="v@e.com", password_hash="x", name="V")
    db.add(other)
    await db.flush()
    db.add(
        HealthProfileAccess(
            owner_user_id=sample_user.id,
            member_user_id=other.id,
            role="viewer",
            status="active",
        )
    )
    await db.flush()

    response = await client.get(
        f"/api/health/page?profile_user_id={sample_user.id}", headers=_headers(other.id)
    )

    assert response.status_code == 200
    assert response.json()["prompts"] == []
