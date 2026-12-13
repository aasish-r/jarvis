"""Goal progress notes: written by suggestion approval, read by the progress and
weekly-summary services. There is no REST route for them (#578)."""

from datetime import date

from app.core.effects import begin_effects, current_effects
from app.domains.goals.progress_service import create_progress, list_progress
from app.domains.goals.schemas import GoalProgressCreate
from app.domains.goals.service import create_goal


async def _goal(db, user, name="Build Jarvis"):
    return await create_goal(db, user.id, {"name": name, "category": "projects"})


def test_progress_payload_ignores_an_old_clients_sentiment():
    """A progress note carries no mood; an old client still sending one is not refused."""
    payload = GoalProgressCreate.model_validate(
        {"note": "Old app note", "date": "2026-05-02", "sentiment": 5}
    )
    assert payload.note == "Old app note"
    assert "sentiment" not in payload.model_dump()


async def test_list_progress_empty(db, sample_user):
    goal = await _goal(db, sample_user)
    assert await list_progress(db, sample_user.id, goal.id) == []


async def test_list_progress_returns_entries_newest_first(db, sample_user):
    goal = await _goal(db, sample_user)
    await create_progress(
        db, sample_user.id, goal.id, {"note": "Good day", "date": date(2026, 5, 1)}
    )
    await create_progress(
        db, sample_user.id, goal.id, {"note": "Great day", "date": date(2026, 5, 2)}
    )

    entries = await list_progress(db, sample_user.id, goal.id)
    assert [e.note for e in entries] == ["Great day", "Good day"]


async def test_progress_is_user_scoped(db, sample_user):
    goal = await _goal(db, sample_user)
    await create_progress(db, sample_user.id, goal.id, {"note": "Mine", "date": date(2026, 5, 2)})
    assert await list_progress(db, "someone-else", goal.id) == []


async def test_create_progress_declares_goals_and_progress_effects(db, sample_user):
    goal = await _goal(db, sample_user)
    begin_effects()
    await create_progress(db, sample_user.id, goal.id, {"note": "Note", "date": date(2026, 5, 2)})
    effects = current_effects()
    assert "goals" in effects
    assert "progress" in effects
