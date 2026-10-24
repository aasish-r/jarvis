from datetime import UTC, datetime, timedelta

import pytest

from app.domains.goals.models import Goal
from app.domains.suggestions.models import Suggestion


class _FailingComposer:
    def __init__(self, llm):
        pass

    async def compose(self, **kwargs):
        raise RuntimeError("forcing template fallback in this test")


@pytest.fixture
async def auth_and_user(client, db):
    res = await client.post(
        "/api/auth/register",
        json={"email": "nudge@example.com", "password": "secret123", "name": "Test"},
    )
    user_id = res.json()["user"]["id"]
    # Goal nudges are unprompted coach contact, gated to push level 4+ (#170).
    from app.domains.settings.models import UserSettings

    db.add(UserSettings(user_id=user_id, push_level=4))
    await db.flush()
    return {"Authorization": f"Bearer {res.json()['token']}"}, user_id


async def test_completed_goal_triggers_activation_nudge(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    completed = Goal(user_id=user_id, name="Ship MVP", category="projects", status="completed")
    inactive = Goal(user_id=user_id, name="Learn music", category="personal", status="inactive")
    db.add_all([completed, inactive])
    await db.flush()

    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    assert len(nudges) >= 1
    assert any("Learn music" in n.body_text for n in nudges)


async def test_stale_goal_triggers_park_nudge(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    stale = Goal(user_id=user_id, name="Learn driving", category="personal", status="active")
    db.add(stale)
    await db.flush()

    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    assert len(nudges) >= 1
    assert any("Learn driving" in n.body_text for n in nudges)


async def test_approve_activation_nudge_activates_goal(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    inactive = Goal(user_id=user_id, name="Learn music", category="personal", status="inactive")
    db.add(inactive)
    await db.flush()

    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import approve_suggestion, generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    activation_nudge = next(n for n in nudges if "Learn music" in n.body_text)

    result = await approve_suggestion(db, activation_nudge)
    assert result["table"] == "goals"
    assert result["id"] is None

    await db.refresh(inactive)
    assert inactive.status == "active"


async def test_slippage_window_reads_from_settings(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    goal = Goal(user_id=user_id, name="Learn driving", category="personal", status="active")
    db.add(goal)
    await db.flush()

    # With a 1-day window, any goal without progress today triggers slippage.
    from app.config import settings

    monkeypatch.setattr(settings, "goal_slippage_window_days", 1)
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    # A nudge was generated for the goal (body text format is irrelevant here).
    assert any(n.goal_id == goal.id for n in nudges)


async def test_slippage_window_respects_recent_progress(db, auth_and_user, monkeypatch):
    from datetime import date as DateT

    _, user_id = auth_and_user
    goal = Goal(user_id=user_id, name="Lift weights", category="fitness", status="active")
    db.add(goal)
    await db.flush()

    from app.domains.goals.models import GoalProgress

    db.add(
        GoalProgress(
            user_id=user_id,
            goal_id=goal.id,
            note="lifted today",
            sentiment=4,
            date=DateT.today(),
            status="confirmed",
        )
    )
    await db.flush()

    from app.config import settings

    monkeypatch.setattr(settings, "goal_slippage_window_days", 1)
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    assert not any(n.goal_id == goal.id for n in nudges)


async def test_composer_called_for_slippage_nudge(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    goal = Goal(
        user_id=user_id,
        name="Practice piano",
        category="personal",
        status="active",
        why="my daughter wants to hear me play",
    )
    db.add(goal)
    await db.flush()

    composed = []

    class FakeComposer:
        def __init__(self, llm):
            pass

        async def compose(self, *, goal_name, why, trigger, last_progress_date, push_level):
            composed.append(
                {
                    "goal_name": goal_name,
                    "why": why,
                    "trigger": trigger,
                    "push_level": push_level,
                }
            )
            from app.ai.goal_nudge_composer import NudgeBody

            return NudgeBody(body_text=f"COMPOSED:{goal_name}:{why}:{trigger}")

    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", FakeComposer)

    from app.domains.suggestions.service import generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    assert any(n.body_text.startswith("COMPOSED:Practice piano") for n in nudges)
    assert composed[0]["why"] == "my daughter wants to hear me play"
    assert composed[0]["trigger"] == "slippage"
    # The composer gets the user's real push level, not a hardcoded 3 (#170).
    assert composed[0]["push_level"] == 4


async def test_composer_failure_falls_back_to_template(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    goal = Goal(user_id=user_id, name="Read more", category="personal", status="active")
    db.add(goal)
    await db.flush()

    class FakeComposer:
        def __init__(self, llm):
            pass

        async def compose(self, **kwargs):
            raise RuntimeError("LLM down")

    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", FakeComposer)

    from app.domains.suggestions.service import generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    # Fallback template still fires with the goal name in the body
    assert any("Read more" in n.body_text for n in nudges)


# --- Honest approve and the resolved-nudge cooldown --------------------------
#
# Approving a "keep it active or park it?" nudge means KEEP: the goal stays (or
# becomes) active. "Park" is not implemented and approving must never resolve
# the suggestion while doing nothing. A resolved nudge (approved or dismissed)
# silences the same goal's nudge for GOAL_NUDGE_COOLDOWN_DAYS, so the coach does
# not immediately re-ask the question the user just answered.


async def test_approve_park_or_keep_nudge_keeps_goal_active(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    goal = Goal(user_id=user_id, name="Learn driving", category="personal", status="active")
    goal.finished_at = datetime(2026, 1, 1, tzinfo=UTC)
    db.add(goal)
    await db.flush()
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import approve_suggestion, generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    nudge = next(n for n in nudges if n.goal_id == goal.id)
    assert nudge.parsed_data["action"] == "park_or_keep"

    result = await approve_suggestion(db, nudge)

    assert result["table"] == "goals"
    assert nudge.status == "approved"
    assert nudge.resolved_at is not None
    await db.refresh(goal)
    assert goal.status == "active"
    assert goal.finished_at is None


async def test_approve_park_or_keep_nudge_is_idempotent(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    goal = Goal(user_id=user_id, name="Learn woodwork", category="personal", status="active")
    db.add(goal)
    await db.flush()
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import approve_suggestion, generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    nudge = next(n for n in nudges if n.goal_id == goal.id)

    await approve_suggestion(db, nudge)
    again = await approve_suggestion(db, nudge)

    assert again["table"] == "goals"
    await db.refresh(goal)
    assert goal.status == "active"
    assert goal.finished_at is None


async def test_unsupported_goal_nudge_action_fails_instead_of_approving(
    db,
    auth_and_user,
):
    _, user_id = auth_and_user
    goal = Goal(user_id=user_id, name="Learn chess", category="personal", status="active")
    db.add(goal)
    await db.flush()
    suggestion = Suggestion(
        user_id=user_id,
        type="goal_nudge",
        body_text="Park Learn chess?",
        parsed_data={"action": "park", "target_goal_id": goal.id},
        goal_id=goal.id,
    )
    db.add(suggestion)
    await db.flush()

    from app.domains.suggestions.service import approve_suggestion

    with pytest.raises(ValueError):
        await approve_suggestion(db, suggestion)

    # The no-op is not reported as success: the row stays pending and no effect
    # claims the goal changed.
    assert suggestion.status == "pending"
    assert suggestion.resolved_at is None
    await db.refresh(goal)
    assert goal.status == "active"


async def test_approved_nudge_is_not_restaged_within_cooldown(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    goal = Goal(user_id=user_id, name="Learn sailing", category="personal", status="active")
    db.add(goal)
    await db.flush()
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import (
        GOAL_NUDGE_COOLDOWN_DAYS,
        approve_suggestion,
        generate_goal_nudges,
    )

    nudges = await generate_goal_nudges(db, user_id)
    assert [n.goal_id for n in nudges] == [goal.id]
    await approve_suggestion(db, nudges[0])

    # Still active and still without recent progress, but the user answered.
    assert await generate_goal_nudges(db, user_id) == []

    # After the cooldown the stale goal may be raised again.
    nudges[0].resolved_at = datetime.now(UTC) - timedelta(days=GOAL_NUDGE_COOLDOWN_DAYS + 1)
    await db.flush()
    assert len(await generate_goal_nudges(db, user_id)) == 1


async def test_dismissed_nudge_is_not_restaged_within_cooldown(db, auth_and_user, monkeypatch):
    _, user_id = auth_and_user
    goal = Goal(user_id=user_id, name="Learn guitar", category="personal", status="active")
    db.add(goal)
    await db.flush()
    monkeypatch.setattr("app.domains.suggestions.service.GoalNudgeComposer", _FailingComposer)

    from app.domains.suggestions.service import (
        GOAL_NUDGE_COOLDOWN_DAYS,
        dismiss_suggestion,
        generate_goal_nudges,
    )

    nudges = await generate_goal_nudges(db, user_id)
    assert [n.goal_id for n in nudges] == [goal.id]
    await dismiss_suggestion(db, nudges[0])

    # Dismiss leaves the goal alone ("park" is not wired) but stops the re-ask.
    await db.refresh(goal)
    assert goal.status == "active"
    assert await generate_goal_nudges(db, user_id) == []

    nudges[0].resolved_at = datetime.now(UTC) - timedelta(days=GOAL_NUDGE_COOLDOWN_DAYS + 1)
    await db.flush()
    assert len(await generate_goal_nudges(db, user_id)) == 1
