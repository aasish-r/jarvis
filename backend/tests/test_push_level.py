"""Push level is a real control (#170): semantics and proactive-path gating."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import select

from app.domains.notifications.models import Notification
from app.domains.settings.push import (
    MAX_PUSH_LEVEL,
    MIN_PUSH_LEVEL,
    PUSH_LEVELS,
    Initiation,
    allows_initiation,
    directness_guide,
    semantics,
)
from app.domains.settings.service import get_or_create, may_initiate
from app.domains.suggestions.models import Suggestion


async def _set_push_level(db, user_id: str, level: int) -> None:
    user_settings = await get_or_create(db, user_id)
    user_settings.push_level = level
    await db.flush()


# --- Semantics ---------------------------------------------------------------


def test_semantics_cover_every_level():
    assert set(PUSH_LEVELS) == set(range(MIN_PUSH_LEVEL, MAX_PUSH_LEVEL + 1))
    for level, spec in PUSH_LEVELS.items():
        assert spec.level == level
        assert spec.name
        assert spec.frequency
        assert spec.directness


def test_allowed_contact_classes_grow_with_level():
    for level in range(MIN_PUSH_LEVEL, MAX_PUSH_LEVEL):
        assert PUSH_LEVELS[level].allows <= PUSH_LEVELS[level + 1].allows


def test_level_one_never_initiates():
    assert not semantics(1).initiates
    for initiation in Initiation:
        assert not allows_initiation(1, initiation)


def test_default_level_keeps_existing_bell_contact_but_no_nudges():
    assert allows_initiation(3, Initiation.REFLECTION)
    assert allows_initiation(3, Initiation.DAY_AHEAD)
    assert not allows_initiation(3, Initiation.GOAL_NUDGE)
    assert not allows_initiation(3, Initiation.PLAN_CHANGE)


def test_only_top_level_proposes_plan_changes_unprompted():
    assert [level for level in PUSH_LEVELS if semantics(level).proposes_plan_changes] == [5]


def test_directness_guide_varies_by_level():
    guides = [directness_guide(level) for level in PUSH_LEVELS]
    assert len(set(guides)) == len(guides)
    assert "observation only" in directness_guide(1)
    assert "challenge" in directness_guide(5)


def test_semantics_clamp_out_of_range_values():
    assert semantics(0) is semantics(1)
    assert semantics(99) is semantics(5)


def test_copy_prompts_embed_the_levels_directness():
    from app.ai.prompts import weekly_summary_prompt

    gentle, _ = weekly_summary_prompt("A", 1, [], {}, [])
    rigorous, _ = weekly_summary_prompt("A", 5, [], {}, [])
    assert directness_guide(1) in gentle
    assert directness_guide(5) in rigorous


# --- The helper --------------------------------------------------------------


async def test_may_initiate_reads_the_users_global_setting(db, sample_user):
    await _set_push_level(db, sample_user.id, 1)
    assert not await may_initiate(db, sample_user.id, Initiation.REFLECTION)

    await _set_push_level(db, sample_user.id, 5)
    assert await may_initiate(db, sample_user.id, Initiation.REFLECTION)


async def test_may_initiate_is_per_user(db):
    from app.core.models import User

    low = User(email="low@example.com", password_hash="x", name="Low")
    high = User(email="high@example.com", password_hash="x", name="High")
    db.add_all([low, high])
    await db.flush()
    await _set_push_level(db, low.id, 1)
    await _set_push_level(db, high.id, 5)

    assert not await may_initiate(db, low.id, Initiation.REFLECTION)
    assert await may_initiate(db, high.id, Initiation.REFLECTION)


# --- Notifications -----------------------------------------------------------


async def test_low_push_level_suppresses_weekly_ready(db, sample_user):
    from app.domains.notifications.service import create_weekly_ready, list_inbox

    await _set_push_level(db, sample_user.id, 1)
    item = await create_weekly_ready(db, sample_user.id, date(2026, 7, 27), "summary-id")

    assert item is None
    assert await list_inbox(db, sample_user.id) == []
    assert (
        await db.scalar(select(Notification).where(Notification.user_id == sample_user.id)) is None
    )


async def test_low_push_level_suppresses_next_day_plan(db, sample_user):
    from app.domains.notifications.service import create_next_day_plan_ready, list_inbox

    await _set_push_level(db, sample_user.id, 1)
    item = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 3))

    assert item is None
    assert await list_inbox(db, sample_user.id) == []


async def test_high_push_level_allows_bell_contact(db, sample_user):
    from app.domains.notifications.service import (
        create_next_day_plan_ready,
        create_weekly_ready,
        list_inbox,
    )

    await _set_push_level(db, sample_user.id, 5)
    weekly = await create_weekly_ready(db, sample_user.id, date(2026, 7, 27), "summary-id")
    next_day = await create_next_day_plan_ready(db, sample_user.id, date(2026, 8, 3))

    assert weekly is not None
    assert next_day is not None
    assert {item.id for item in await list_inbox(db, sample_user.id)} == {
        weekly.id,
        next_day.id,
    }


async def test_changing_push_level_changes_bell_contact(client, db):
    from app.domains.notifications.service import create_next_day_plan_ready

    register = await client.post(
        "/api/auth/register",
        json={"email": "level@example.com", "password": "secret123", "name": "Level"},  # noqa: S105  # pragma: allowlist secret
    )
    user_id = register.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {register.json()['token']}"}

    await client.patch("/api/settings", headers=headers, json={"push_level": 3})
    assert await create_next_day_plan_ready(db, user_id, date(2026, 8, 3)) is not None

    await client.patch("/api/settings", headers=headers, json={"push_level": 1})
    assert await create_next_day_plan_ready(db, user_id, date(2026, 8, 4)) is None

    await client.patch("/api/settings", headers=headers, json={"push_level": 5})
    assert await create_next_day_plan_ready(db, user_id, date(2026, 8, 5)) is not None


# --- Suggestions (goal nudges) ----------------------------------------------


class _FailingComposer:
    """Forces the deterministic fallback copy, so no LLM is involved."""

    def __init__(self, llm):
        pass

    async def compose(self, **kwargs):
        raise RuntimeError("forcing template fallback in this test")


async def test_low_push_level_suppresses_goal_nudges(db, sample_user, monkeypatch):
    from app.domains.goals.models import Goal
    from app.domains.suggestions.service import generate_goal_nudges

    db.add(Goal(user_id=sample_user.id, name="Read more", category="personal", status="active"))
    await db.flush()
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    await _set_push_level(db, sample_user.id, 3)
    nudges = await generate_goal_nudges(db, sample_user.id)

    assert nudges == []
    staged = (
        await db.scalars(select(Suggestion).where(Suggestion.user_id == sample_user.id))
    ).all()
    assert staged == []


async def test_high_push_level_stages_goal_nudges(db, sample_user, monkeypatch):
    from app.domains.goals.models import Goal
    from app.domains.suggestions.service import generate_goal_nudges

    db.add(Goal(user_id=sample_user.id, name="Read more", category="personal", status="active"))
    await db.flush()
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    await _set_push_level(db, sample_user.id, 4)
    nudges = await generate_goal_nudges(db, sample_user.id)

    assert len(nudges) == 1
    assert nudges[0].type == "goal_nudge"


async def test_goal_nudge_composer_receives_the_users_real_level(db, sample_user, monkeypatch):
    from app.ai.goal_nudge_composer import NudgeBody
    from app.domains.goals.models import Goal
    from app.domains.suggestions.service import generate_goal_nudges

    captured: dict[str, int] = {}

    class CaptureComposer:
        def __init__(self, llm):
            pass

        async def compose(self, *, push_level, **_kwargs):
            captured["push_level"] = push_level
            return NudgeBody(body_text="Want to get back to reading?")

    db.add(Goal(user_id=sample_user.id, name="Read more", category="personal", status="active"))
    await db.flush()
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", CaptureComposer)
    await _set_push_level(db, sample_user.id, 5)

    await generate_goal_nudges(db, sample_user.id)

    assert captured["push_level"] == 5


# --- Boundaries: what push level does not gate ------------------------------


async def test_user_configured_reminders_bypass_push_level(db, sample_user):
    from app.domains.notifications.service import schedule

    await _set_push_level(db, sample_user.id, 1)
    item = await schedule(
        db,
        sample_user.id,
        kind="task_reminder",
        title="Call amma",
        body="You asked to be reminded.",
        deep_link="/tasks",
        send_at=datetime.now(UTC),
        ref_id="task-1",
    )

    assert item.id is not None


async def test_low_push_level_does_not_block_reflection_generation(db, sample_user):
    from app.ai.schemas import DailyReflectionResult
    from app.domains.daily_reflections.service import generate_if_missing

    class FakeLLM:
        async def complete(self, *_args, **_kwargs):
            return DailyReflectionResult(
                narrative="A steady day.", reflection_question="What felt good?"
            )

    await _set_push_level(db, sample_user.id, 1)
    reflection = await generate_if_missing(
        db, sample_user.id, date(2026, 8, 3), "Sam", llm=FakeLLM()
    )

    assert reflection is not None
    assert reflection.push_level_used == 1
