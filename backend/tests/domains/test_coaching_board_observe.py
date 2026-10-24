"""The board's deterministic coach read (#222).

``POST /api/coaching/board/observe`` returns at most one grounded observation,
one ambient line, two suggestions and one learning card; its only write is the
coaching signal state for the raised observation. Push level gates the ambient
line and suggestions, journal consent gates the learning card, and dismissal
feeds the framework's two-ignore suppression.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.core.models import User
from app.domains.coaching.models import CoachingSignalState
from app.domains.conversation.models import Conversation, Message
from app.domains.learnings.models import Learning, LearningEvidence
from app.domains.notifications.models import Notification
from app.domains.settings import service as settings_service
from app.domains.tasks.models import Task

DAY = date(2026, 10, 23)


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


async def _set_push_level(db, user_id: str, level: int) -> None:
    settings = await settings_service.get_or_create(db, user_id)
    settings.push_level = level
    await db.flush()


async def _set_consent(db, user_id: str, **families: bool) -> None:
    settings = await settings_service.get_or_create(db, user_id)
    settings.coach_sources = {**settings.coach_sources, **families}
    await db.flush()


async def _task(db, user_id: str, title: str = "Old card", **fields) -> Task:
    defaults = {"status": "confirmed"}
    defaults.update(fields)
    task = Task(user_id=user_id, title=title, **defaults)
    db.add(task)
    await db.flush()
    return task


async def _stale_task(db, user_id: str, *, title: str, days: int) -> Task:
    return await _task(
        db, user_id, title, status="scheduled", scheduled_date=DAY - timedelta(days=days)
    )


async def _observe(client, user_id: str, *, trigger: str = "opened"):
    return await client.post(
        "/api/coaching/board/observe",
        headers=_headers(user_id),
        json={"date": DAY.isoformat(), "trigger": trigger},
    )


async def _dismiss(client, user_id: str, signal_id: str):
    return await client.post(
        "/api/coaching/board/dismiss",
        headers=_headers(user_id),
        json={"signal_id": signal_id},
    )


async def _learning(db, user_id: str, *, with_evidence: bool = True) -> Learning:
    learning = Learning(
        user_id=user_id,
        title="Protect the first hour",
        lesson="Deep work lands before the inbox.",
        status="active",
    )
    db.add(learning)
    await db.flush()
    if with_evidence:
        db.add(
            LearningEvidence(
                user_id=user_id,
                learning_id=learning.id,
                occurred_on=DAY,
                polarity="noticed",
                summary="Two calm mornings.",
            )
        )
        await db.flush()
    return learning


async def test_observe_returns_one_observation_the_more_flag_and_writes_only_coach_state(
    client, db, sample_user
):
    first = await _stale_task(db, sample_user.id, title="Parked one", days=20)
    second = await _stale_task(db, sample_user.id, title="Parked two", days=30)
    before = {
        task.id: (task.status, task.scheduled_date, task.deferred_count, task.updated_at)
        for task in (first, second)
    }

    response = await _observe(client, sample_user.id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["observation"] is not None
    observation = body["observation"]
    assert observation["signal_id"].startswith("task_stale:task:")
    assert observation["statement"]
    assert observation["question"]
    assert observation["sample_size"] in (20, 30)
    assert isinstance(observation["provenance"], str)
    assert observation["provenance"] in {"Board · Parked one", "Board · Parked two"}
    assert body["more"] is True
    assert "coaching" in response.headers.get("x-data-effects", "").split(",")

    for task in (first, second):
        await db.refresh(task)
        assert (task.status, task.scheduled_date, task.deferred_count, task.updated_at) == before[
            task.id
        ]
    assert (await db.execute(select(Message))).scalars().all() == []
    assert (await db.execute(select(Conversation))).scalars().all() == []
    assert (await db.execute(select(Notification))).scalars().all() == []

    states = list((await db.execute(select(CoachingSignalState))).scalars().all())
    raised = [state for state in states if state.last_raised_at is not None]
    assert len(raised) == 1
    assert raised[0].kind == "task_stale"
    assert raised[0].raised_count == 1


async def test_a_raised_observation_cools_down_and_the_next_candidate_surfaces(
    client, db, sample_user
):
    await _stale_task(db, sample_user.id, title="Parked one", days=20)
    await _stale_task(db, sample_user.id, title="Parked two", days=30)

    first = (await _observe(client, sample_user.id)).json()
    second = (await _observe(client, sample_user.id)).json()

    assert first["observation"] is not None
    assert second["observation"] is not None
    assert first["observation"]["signal_id"] != second["observation"]["signal_id"]
    assert first["more"] is True
    assert second["more"] is False


async def test_push_levels_one_and_two_keep_the_observation_but_hide_the_ambient_line(
    client, db, sample_user
):
    parked = await _stale_task(db, sample_user.id, title="Parked", days=20)
    # A carried card gives the ambient facts something true to say. Both cards
    # are carried; the read's own order picks which one the line names.
    carried = await _task(
        db,
        sample_user.id,
        "Carried card",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=1),
    )

    await _set_push_level(db, sample_user.id, 2)
    quiet = (await _observe(client, sample_user.id)).json()
    assert quiet["observation"] is not None
    assert quiet["ambient_line"] is None
    assert quiet["suggestions"] == []

    await _set_push_level(db, sample_user.id, 3)
    # The raised observation is cooling down now, but the read still composes the
    # deterministic ambient line and proposals from the same grounded facts.
    loud = (await _observe(client, sample_user.id)).json()
    assert loud["ambient_line"] is not None
    assert "carried" in loud["ambient_line"].lower()
    assert 1 <= len(loud["suggestions"]) <= 2
    assert loud["suggestions"][0]["id"]
    assert loud["suggestions"][0]["title"]
    assert loud["suggestions"][0]["task_id"] in {parked.id, carried.id}

    again = (await _observe(client, sample_user.id)).json()
    assert again["ambient_line"] == loud["ambient_line"]
    assert again["suggestions"] == loud["suggestions"]


async def test_carried_copy_is_pluralised(client, db, sample_user):
    await _task(
        db,
        sample_user.id,
        "Call the dentist",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=1),
    )

    body = (await _observe(client, sample_user.id)).json()

    assert body["ambient_line"] is not None
    assert "has been carried 1 day —" in body["ambient_line"]
    assert "1 days" not in body["ambient_line"]
    assert body["suggestions"][0]["reason"] == "carried 1 day"


async def test_suggestions_carry_kind_task_title_and_human_reasons(client, db, sample_user):
    await _task(
        db,
        sample_user.id,
        "Carried card",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=3),
    )
    await _task(db, sample_user.id, "Quick card", estimated_minutes=25)

    body = (await _observe(client, sample_user.id)).json()
    suggestions = body["suggestions"]

    assert [suggestion["kind"] for suggestion in suggestions] == ["carried", "quick_win"]
    assert suggestions[0]["task_title"] == "Carried card"
    assert suggestions[0]["reason"] == "carried 3 days"
    assert suggestions[0]["task_id"]
    assert suggestions[1]["task_title"] == "Quick card"
    assert suggestions[1]["reason"] == "quick win · 25 min"


async def test_a_stale_observation_suggestion_states_parked_days_and_moves(client, db, sample_user):
    # Unscheduled (SOMEDAY) and parked 21 local days from the day it landed.
    await _task(
        db,
        sample_user.id,
        "Parked and moved",
        created_at=datetime(2026, 10, 2, 12, 0, 0),
        deferred_count=4,
    )

    body = (await _observe(client, sample_user.id)).json()
    suggestions = body["suggestions"]

    assert len(suggestions) == 1
    assert suggestions[0]["kind"] == "stale"
    assert suggestions[0]["task_title"] == "Parked and moved"
    assert suggestions[0]["reason"] == "parked 21 days · moved 4×"


async def test_the_overcommitted_suggestion_names_no_single_task(client, db, sample_user):
    for index in range(5):
        await _task(
            db, sample_user.id, f"Today card {index}", status="scheduled", scheduled_date=DAY
        )

    body = (await _observe(client, sample_user.id)).json()
    suggestions = body["suggestions"]

    assert len(suggestions) == 1
    assert suggestions[0]["kind"] == "overcommitted"
    assert suggestions[0]["task_title"] is None
    assert suggestions[0]["task_id"] is None
    assert suggestions[0]["reason"] == "5 cards · about 150 min"


async def test_learning_card_is_grounded_and_gated_by_journal_consent(client, db, sample_user):
    await _learning(db, sample_user.id)

    card = (await _observe(client, sample_user.id)).json()["learning_card"]

    assert card is not None
    assert card["title"] == "Protect the first hour"
    assert card["lesson"] == "Deep work lands before the inbox."
    assert card["evidence_count"] == 1
    assert card["source_date"] == DAY.isoformat()

    await _set_consent(db, sample_user.id, journal=False)
    assert (await _observe(client, sample_user.id)).json()["learning_card"] is None

    await _set_consent(db, sample_user.id, journal=True)
    assert (await _observe(client, sample_user.id)).json()["learning_card"] is not None


async def test_learning_card_hides_at_zero_evidence(client, db, sample_user):
    await _learning(db, sample_user.id, with_evidence=False)

    assert (await _observe(client, sample_user.id)).json()["learning_card"] is None


async def test_dismissal_records_ignored_and_two_ignores_suppress_the_signal(
    client, db, sample_user
):
    await _stale_task(db, sample_user.id, title="Only parked", days=20)
    observation = (await _observe(client, sample_user.id)).json()["observation"]
    assert observation is not None

    dismissed = await _dismiss(client, sample_user.id, observation["signal_id"])
    assert dismissed.status_code == 200, dismissed.text
    assert dismissed.json() == {"ok": True}
    state = (await db.execute(select(CoachingSignalState))).scalars().one()
    assert state.last_outcome == "ignored"

    again = await _dismiss(client, sample_user.id, observation["signal_id"])
    assert again.status_code == 200, again.text
    await db.refresh(state)
    assert state.suppressed_until is not None
    assert state.suppressed_until > datetime.now(UTC).replace(tzinfo=None) + timedelta(days=20)

    # The suppressed observation is no longer offered.
    assert (await _observe(client, sample_user.id)).json()["observation"] is None


async def test_observe_and_dismiss_validate_their_input(client, db, sample_user):
    assert (
        await client.post(
            "/api/coaching/board/observe",
            headers=_headers(sample_user.id),
            json={"trigger": "on_a_timer"},
        )
    ).status_code == 422
    assert (await _dismiss(client, sample_user.id, "task_stale:task:missing")).status_code == 404
    assert (await _dismiss(client, sample_user.id, "not-a-signal-id")).status_code == 422


@pytest.mark.parametrize("level", [1, 2, 3, 4, 5])
async def test_board_initiation_is_allowed_only_from_level_three(client, db, sample_user, level):
    await _set_push_level(db, sample_user.id, level)
    await _task(
        db,
        sample_user.id,
        "Carried card",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=1),
    )

    body = (await _observe(client, sample_user.id)).json()

    if level < 3:
        assert body["ambient_line"] is None
        assert body["suggestions"] == []
    else:
        assert body["ambient_line"] is not None
        assert body["suggestions"]


async def test_a_foreign_users_signal_cannot_be_dismissed(client, db, sample_user):
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _stale_task(db, other.id, title="Not yours", days=20)
    observation = (await _observe(client, other.id)).json()["observation"]
    assert observation is not None

    response = await _dismiss(client, sample_user.id, observation["signal_id"])

    assert response.status_code == 404
