import pytest

from app.domains.goals.models import Goal


@pytest.fixture
async def auth_and_user(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "nudge@example.com", "password": "secret123", "name": "Test"},
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}, res.json()["user"]["id"]


async def test_completed_goal_triggers_activation_nudge(db, auth_and_user):
    _, user_id = auth_and_user
    completed = Goal(user_id=user_id, name="Ship MVP", category="projects", status="completed")
    inactive = Goal(user_id=user_id, name="Learn music", category="personal", status="inactive")
    db.add_all([completed, inactive])
    await db.flush()

    from app.domains.suggestions.service import generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    assert len(nudges) >= 1
    assert any("Learn music" in n.body_text for n in nudges)


async def test_stale_goal_triggers_park_nudge(db, auth_and_user):
    _, user_id = auth_and_user
    stale = Goal(user_id=user_id, name="Learn driving", category="personal", status="active")
    db.add(stale)
    await db.flush()

    from app.domains.suggestions.service import generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    assert len(nudges) >= 1
    assert any("Learn driving" in n.body_text for n in nudges)


async def test_approve_activation_nudge_activates_goal(db, auth_and_user):
    _, user_id = auth_and_user
    inactive = Goal(user_id=user_id, name="Learn music", category="personal", status="inactive")
    db.add(inactive)
    await db.flush()

    from app.domains.suggestions.service import approve_suggestion, generate_goal_nudges

    nudges = await generate_goal_nudges(db, user_id)
    activation_nudge = next(n for n in nudges if "Learn music" in n.body_text)

    result = await approve_suggestion(db, activation_nudge)
    assert result["table"] == "goals"
    assert result["id"] is None

    await db.refresh(inactive)
    assert inactive.status == "active"
