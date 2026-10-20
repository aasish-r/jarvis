import pytest

from app.domains.goals.models import Goal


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
