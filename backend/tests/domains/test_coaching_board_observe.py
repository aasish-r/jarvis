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


async def _parked_task(db, user_id: str, *, title: str, parked: int = 21, moves: int = 0) -> Task:
    """An unscheduled (SOMEDAY) card aged into the stale rule."""
    return await _task(
        db,
        user_id,
        title,
        created_at=datetime.combine(DAY - timedelta(days=parked), datetime.min.time()),
        deferred_count=moves,
    )


def _sections(body) -> list[tuple[str, str]]:
    return [(item["section"], item["kind"]) for item in body["suggestions"]]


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
    # The client gets the named card so the sticky note is never duplicated as a
    # suggestion below it.
    assert observation["subject_task_id"] in {first.id, second.id}
    assert observation["signal_id"].split(":")[-1] == observation["subject_task_id"]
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
    # deterministic suggestions from the same grounded facts. The ambient line is
    # reserved for the day shape, and two cards is not an overcommitted day.
    loud = (await _observe(client, sample_user.id)).json()
    assert loud["ambient_line"] is None
    assert loud["suggestions"]
    assert [item["section"] for item in loud["suggestions"]] == ["today"]
    assert loud["suggestions"][0]["kind"] == "carried"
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

    # The carried fact is a card now; the ambient line stays reserved for the
    # day's shape, so it is absent on this quiet board.
    assert body["ambient_line"] is None
    assert body["suggestions"][0]["kind"] == "carried"
    assert body["suggestions"][0]["section"] == "today"
    assert body["suggestions"][0]["reason"] == "carried 1 day"
    assert "1 days" not in body["suggestions"][0]["reason"]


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
    assert suggestions[0]["section"] == "today"
    assert suggestions[0]["task_title"] == "Carried card"
    assert suggestions[0]["title"] == "Keep 'Carried card' on today"
    assert suggestions[0]["reason"] == "carried 3 days"
    assert suggestions[0]["task_id"]
    assert suggestions[0]["on_date"] is None
    assert suggestions[1]["section"] == "today"
    assert suggestions[1]["task_title"] == "Quick card"
    assert suggestions[1]["reason"] == "quick win · 25 min"


async def test_a_task_write_to_backlog_changes_the_next_observes_suggestions(
    client, db, sample_user
):
    """A status move is a board fact: the next read re-derives the suggestions.

    ``board_changed`` is only the client saying "ask again"; the same read with
    the ordinary trigger agrees, so the trigger never changes what is true.
    """
    task = await _task(
        db,
        sample_user.id,
        "Call the dentist",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=1),
    )
    before = (await _observe(client, sample_user.id)).json()
    assert [item["kind"] for item in before["suggestions"]] == ["carried"]
    assert before["suggestions"][0]["task_id"] == task.id

    # The card's detail editor moves it to the backlog: confirmed and no day,
    # so the card leaves TODAY instead of staying there as a carried card.
    moved = await client.patch(
        f"/api/tasks/{task.id}",
        headers=_headers(sample_user.id),
        json={"status": "confirmed", "scheduled_date": None},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["scheduled_date"] is None

    after = await _observe(client, sample_user.id, trigger="board_changed")
    assert after.status_code == 200, after.text
    assert after.json()["suggestions"] == []

    # An ordinary read sees exactly the same board: the trigger names when to
    # ask, never what is true.
    assert (await _observe(client, sample_user.id)).json()["suggestions"] == []


async def test_a_stale_observation_suggestion_states_parked_days_and_moves(client, db, sample_user):
    moved = await _parked_task(db, sample_user.id, title="Parked and moved", parked=21, moves=4)
    # A second stale card keeps the group visible: the one the observation note
    # already names is never repeated as a card.
    other = await _parked_task(db, sample_user.id, title="Older parked", parked=25)

    body = (await _observe(client, sample_user.id)).json()
    suggestions = body["suggestions"]
    observation_task_id = body["observation"]["signal_id"].split(":")[-1]

    assert len(suggestions) == 1
    card = suggestions[0]
    assert card["kind"] == "stale"
    assert card["section"] == "worth_a_look"
    assert card["task_id"] != observation_task_id
    assert card["task_id"] in {moved.id, other.id}
    expected_reason = (
        "parked 21 days · moved 4×" if card["task_id"] == moved.id else "parked 25 days"
    )
    assert card["reason"] == expected_reason


async def test_the_day_shape_is_one_ambient_line_not_a_card(client, db, sample_user):
    for index in range(5):
        await _task(
            db,
            sample_user.id,
            f"Today card {index}",
            status="scheduled",
            scheduled_date=DAY,
            estimated_minutes=30,
        )

    body = (await _observe(client, sample_user.id)).json()

    assert body["ambient_line"] is not None
    assert "5 cards today and about 2 h 30 min of work" in body["ambient_line"]
    assert "more than a day holds" in body["ambient_line"]
    assert body["suggestions"] == []


async def test_today_section_offers_carried_then_the_nearest_deadline(client, db, sample_user):
    await _task(
        db,
        sample_user.id,
        "Call the dentist",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=1),
    )
    late = await _task(db, sample_user.id, "Post the form", due_date=DAY - timedelta(days=3))
    today_due = await _task(db, sample_user.id, "Pay the bill", due_date=DAY)
    await _task(db, sample_user.id, "Quick card", estimated_minutes=10)

    body = (await _observe(client, sample_user.id)).json()

    # The section caps at two: the carried card, then the nearest deadline. The
    # quick win and the second deadline wait for the next pass.
    assert _sections(body) == [("today", "carried"), ("today", "due_today")]
    carried, overdue = body["suggestions"]
    assert carried["title"] == "Keep 'Call the dentist' on today"
    assert carried["reason"] == "carried 1 day"
    assert overdue["task_id"] == late.id
    assert overdue["title"] == "'Post the form' is due — put it on today?"
    assert overdue["reason"] == "due 3 days ago"
    offered = {item["task_id"] for item in body["suggestions"]}
    assert today_due.id not in offered


async def test_a_due_today_card_is_an_add_to_today(client, db, sample_user):
    card = await _task(db, sample_user.id, "Pay the bill", due_date=DAY)

    body = (await _observe(client, sample_user.id)).json()

    assert _sections(body) == [("today", "due_today")]
    suggestion = body["suggestions"][0]
    assert suggestion["task_id"] == card.id
    assert suggestion["task_title"] == "Pay the bill"
    assert suggestion["title"] == "'Pay the bill' is due today — put it on today?"
    assert suggestion["reason"] == "due today"
    assert suggestion["on_date"] is None


async def test_a_deadline_inside_the_week_wins_over_a_quick_win(client, db, sample_user):
    due_soon = await _task(
        db,
        sample_user.id,
        "Write the talk",
        estimated_minutes=15,
        due_date=DAY + timedelta(days=3),
    )
    far = await _task(
        db,
        sample_user.id,
        "Renew the pass",
        estimated_minutes=10,
        due_date=DAY + timedelta(days=10),
    )

    body = (await _observe(client, sample_user.id)).json()

    # The 15-minute card due this week is offered to the week, not as a today
    # quick win; the far deadline does not claim a week slot, so it is the win.
    assert _sections(body) == [("today", "quick_win"), ("this_week", "due_this_week")]
    quick, week = body["suggestions"]
    assert quick["task_id"] == far.id
    assert quick["reason"] == "quick win · 10 min"
    assert week["task_id"] == due_soon.id
    assert week["on_date"] == (DAY + timedelta(days=3)).isoformat()


async def test_this_week_section_orders_by_due_date_and_caps_at_two(client, db, sample_user):
    seven = await _task(db, sample_user.id, "Day seven", due_date=DAY + timedelta(days=7))
    two = await _task(db, sample_user.id, "Day two", due_date=DAY + timedelta(days=2))
    five = await _task(db, sample_user.id, "Day five", due_date=DAY + timedelta(days=5))
    tomorrow = await _task(db, sample_user.id, "Day one", due_date=DAY + timedelta(days=1))
    await _task(db, sample_user.id, "Day eight", due_date=DAY + timedelta(days=8))

    body = (await _observe(client, sample_user.id)).json()
    suggestions = body["suggestions"]

    assert _sections(body) == [
        ("this_week", "due_this_week"),
        ("this_week", "due_this_week"),
    ]
    assert [item["task_id"] for item in suggestions] == [two.id, five.id]
    assert [item["on_date"] for item in suggestions] == [
        (DAY + timedelta(days=2)).isoformat(),
        (DAY + timedelta(days=5)).isoformat(),
    ]
    # DAY is a Friday: two days out is Sunday.
    assert suggestions[0]["title"] == "'Day two' is due Sunday — give it a day"
    assert suggestions[0]["reason"] == "due Sun 25 Oct"
    offered = {item["task_id"] for item in suggestions}
    # A card due tomorrow is neither today's nor this week's offer; eight days
    # out is beyond the horizon.
    assert tomorrow.id not in offered
    assert seven.id not in offered


async def test_the_carried_card_the_observation_names_is_not_repeated(client, db, sample_user):
    named = await _task(
        db,
        sample_user.id,
        "Old promise",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=20),
        created_at=datetime(2026, 10, 2, 12, 0, 0),
    )
    other = await _task(
        db,
        sample_user.id,
        "Still carried",
        status="scheduled",
        scheduled_date=DAY - timedelta(days=1),
        created_at=datetime(2026, 10, 20, 12, 0, 0),
    )

    body = (await _observe(client, sample_user.id)).json()

    assert body["observation"]["subject_task_id"] == named.id
    offered = [item["task_id"] for item in body["suggestions"]]
    assert named.id not in offered
    assert other.id in offered


async def test_the_quick_win_does_not_follow_the_drawers_order(client, db, sample_user):
    older = await _parked_task(db, sample_user.id, title="Older win", parked=10)
    older.estimated_minutes = 20
    older.board_rank = 2048
    newer = await _parked_task(db, sample_user.id, title="Newer win", parked=2)
    newer.estimated_minutes = 20
    newer.board_rank = 1024
    await db.flush()

    # My order would put the newer card first (lower rank); the coach's offer
    # must not change with the drawer's mode.
    body = (await _observe(client, sample_user.id)).json()
    quick = next(item for item in body["suggestions"] if item["kind"] == "quick_win")

    assert quick["task_id"] == older.id


async def test_a_card_due_on_the_seventh_day_is_offered(client, db, sample_user):
    seven = await _task(db, sample_user.id, "Day seven", due_date=DAY + timedelta(days=7))

    body = (await _observe(client, sample_user.id)).json()

    assert _sections(body) == [("this_week", "due_this_week")]
    assert body["suggestions"][0]["task_id"] == seven.id
    assert body["suggestions"][0]["on_date"] == (DAY + timedelta(days=7)).isoformat()


async def test_a_card_past_the_seven_day_horizon_is_not_offered(client, db, sample_user):
    await _task(db, sample_user.id, "Day eight", due_date=DAY + timedelta(days=8))

    body = (await _observe(client, sample_user.id)).json()

    assert body["suggestions"] == []


async def test_one_card_is_offered_once_even_when_it_fits_two_kinds(client, db, sample_user):
    # Due today and small: the deadline wins, so it appears under today once and
    # never again as the quick win.
    card = await _task(db, sample_user.id, "Pay the bill", due_date=DAY, estimated_minutes=10)

    body = (await _observe(client, sample_user.id)).json()

    assert _sections(body) == [("today", "due_today")]
    assert [item["task_id"] for item in body["suggestions"]] == [card.id]


async def test_a_week_card_is_not_offered_on_today(client, db, sample_user):
    await _task(db, sample_user.id, "Due now", due_date=DAY - timedelta(days=1))

    body = (await _observe(client, sample_user.id)).json()

    assert _sections(body) == [("today", "due_today")]
    assert body["suggestions"][0]["on_date"] is None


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
        assert body["suggestions"]
        assert body["suggestions"][0]["section"] == "today"


async def test_a_foreign_users_signal_cannot_be_dismissed(client, db, sample_user):
    other = User(email="other@example.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _stale_task(db, other.id, title="Not yours", days=20)
    observation = (await _observe(client, other.id)).json()["observation"]
    assert observation is not None

    response = await _dismiss(client, sample_user.id, observation["signal_id"])

    assert response.status_code == 404
