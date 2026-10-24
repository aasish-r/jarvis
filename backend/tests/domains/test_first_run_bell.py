"""First-run staging in the bell (#180): one-time observation as a coaching offer.

The referee is Ruling 15: the first coaching contact is one true observation,
delivered as a bell Suggestion, staged lazily when the bell is evaluated. These
tests pin the one-time state, the hide-at-zero rule, the consent/push gates, the
web + Android bell seams and the approve-to-conversation path.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.effects import drain_effects
from app.domains.coaching.first_run import first_observation
from app.domains.coaching.models import CoachingSignalState
from app.domains.notifications.models import Notification
from app.domains.planner.models import TimeBlock
from app.domains.settings.service import get_or_create, update_settings
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.first_run import ensure_first_observation, first_run_pending
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.service import list_pending

IST = ZoneInfo("Asia/Kolkata")
TTL_DAYS = 7


def _today() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def _headers(user_id: str) -> dict[str, str]:
    from app.core.auth.service import create_token

    return {"Authorization": f"Bearer {create_token(user_id)}"}


def _block(user_id: str, *, days_ago: int, hour: int, status: str) -> TimeBlock:
    local_start = datetime.combine(_today() - timedelta(days=days_ago), time(hour, 0))
    starts_at = local_start.replace(tzinfo=IST).astimezone(UTC)
    return TimeBlock(
        user_id=user_id,
        title="Deep work",
        block_type="focus",
        source="manual",
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=45),
        status=status,
    )


async def _seed_grounded(db, user_id: str) -> None:
    db.add_all(
        [
            _block(user_id, days_ago=1, hour=10, status="done"),
            _block(user_id, days_ago=2, hour=15, status="cancelled"),
            _block(user_id, days_ago=3, hour=16, status="cancelled"),
        ]
    )
    await db.flush()


async def _set_push_level(db, user_id: str, level: int) -> None:
    settings = await get_or_create(db, user_id)
    settings.push_level = level
    await db.flush()


async def _set_consent(db, user_id: str, **families: bool) -> None:
    settings = await get_or_create(db, user_id)
    await update_settings(db, settings, {"coach_sources": families})


async def _staged(db) -> list[Suggestion]:
    return list((await db.scalars(select(Suggestion))).all())


async def _state_rows(db) -> list[CoachingSignalState]:
    return list((await db.scalars(select(CoachingSignalState))).all())


# --- the one-time staging contract -----------------------------------------


async def test_ensure_stages_one_offer_and_marks_first_run(db, sample_user):
    today = _today()
    await _seed_grounded(db, sample_user.id)

    suggestion = await ensure_first_observation(db, sample_user.id, today=today)

    assert suggestion is not None
    assert suggestion.type == coaching_suggestions.COACHING_OFFER
    parsed = suggestion.parsed_data
    assert parsed["signal_kind"] == "first_observation"
    assert parsed["ref_type"] is None and parsed["ref_id"] is None
    assert parsed["expires_at"] == (today + timedelta(days=TTL_DAYS)).isoformat()
    assert parsed["what"] and parsed["proposal"]

    signal = await first_observation(db, sample_user.id, today=today)
    assert signal is not None
    assert suggestion.body_text == f"{signal.statement} {signal.question}"

    states = await _state_rows(db)
    assert len(states) == 1
    assert states[0].kind == "first_observation"
    assert states[0].ref_type == "" and states[0].ref_id == ""
    assert states[0].raised_count == 1

    # One-time: a second evaluation stages nothing and adds no row.
    assert await ensure_first_observation(db, sample_user.id, today=today) is None
    assert len(await _staged(db)) == 1
    assert len(await list_pending(db, sample_user.id)) == 1


async def test_hide_at_zero_writes_no_item_and_no_state(db, sample_user):
    today = _today()
    drain_effects()

    assert await ensure_first_observation(db, sample_user.id, today=today) is None
    assert await _staged(db) == []
    assert await _state_rows(db) == []
    assert list((await db.scalars(select(Notification))).all()) == []
    assert drain_effects() == []


async def test_consent_off_writes_nothing(db, sample_user):
    today = _today()
    await _seed_grounded(db, sample_user.id)
    await _set_consent(db, sample_user.id, calendar_timetable=False)

    assert await ensure_first_observation(db, sample_user.id, today=today) is None
    assert await _staged(db) == []
    assert await _state_rows(db) == []


async def test_push_level_one_writes_nothing_and_two_stages(db, sample_user):
    today = _today()
    await _seed_grounded(db, sample_user.id)
    await _set_push_level(db, sample_user.id, 1)

    assert await ensure_first_observation(db, sample_user.id, today=today) is None
    assert await _staged(db) == []

    await _set_push_level(db, sample_user.id, 2)
    suggestion = await ensure_first_observation(db, sample_user.id, today=today)
    assert suggestion is not None
    assert suggestion.type == coaching_suggestions.COACHING_OFFER


async def test_prior_coaching_suggestion_blocks_first_run(db, sample_user):
    from app.core.models import InputSource

    today = _today()
    await _seed_grounded(db, sample_user.id)
    source = InputSource(user_id=sample_user.id, type="journal", content="I should run", date=today)
    db.add(source)
    await db.flush()
    await coaching_suggestions.create_coaching_candidate(
        db,
        sample_user.id,
        input_source_id=source.id,
        quote="I should run more",
        what="Run more",
        source_date=today,
        today=today,
    )

    assert await first_run_pending(db, sample_user.id) is False
    assert await ensure_first_observation(db, sample_user.id, today=today) is None


async def test_prior_raised_signal_blocks_first_run(db, sample_user):
    today = _today()
    await _seed_grounded(db, sample_user.id)
    db.add(
        CoachingSignalState(
            user_id=sample_user.id, kind="timetable.sleep_shape_gap", raised_count=1
        )
    )
    await db.flush()

    assert await first_run_pending(db, sample_user.id) is False
    assert await ensure_first_observation(db, sample_user.id, today=today) is None


async def test_staging_declares_the_suggestions_effect(db, sample_user):
    today = _today()
    await _seed_grounded(db, sample_user.id)
    drain_effects()

    await ensure_first_observation(db, sample_user.id, today=today)

    effects = drain_effects()
    assert "suggestions" in effects
    assert "coaching" in effects


# --- the bell seams ---------------------------------------------------------


async def test_web_bell_read_stages_lazily_and_never_duplicates(client, db, sample_user):
    await _seed_grounded(db, sample_user.id)

    first = await client.get("/api/suggestions", headers=_headers(sample_user.id))
    assert first.status_code == 200, first.text
    items = first.json()
    assert len(items) == 1
    assert items[0]["type"] == coaching_suggestions.COACHING_OFFER
    assert items[0]["parsed_data"]["signal_kind"] == "first_observation"
    assert "focus and task blocks" in items[0]["body_text"]
    assert "suggestions" in (first.headers.get("x-data-effects") or "")

    second = await client.get("/api/suggestions", headers=_headers(sample_user.id))
    assert [item["id"] for item in second.json()] == [items[0]["id"]]
    count = await client.get("/api/suggestions/count", headers=_headers(sample_user.id))
    assert count.json() == {"count": 1}


async def test_empty_account_bell_renders_nothing(client, db, sample_user):
    suggestions = await client.get("/api/suggestions", headers=_headers(sample_user.id))
    count = await client.get("/api/suggestions/count", headers=_headers(sample_user.id))
    conversation = await client.get("/api/conversation", headers=_headers(sample_user.id))

    assert suggestions.json() == []
    assert count.json() == {"count": 0}
    assert conversation.status_code == 200
    assert conversation.json()["pending_suggestions"] == []
    assert await _staged(db) == []


async def test_android_bell_read_stages_for_paired_device(client, db, sample_user):
    """The device-token bell reads pending suggestions off GET /api/conversation."""
    await _seed_grounded(db, sample_user.id)

    response = await client.get("/api/conversation", headers=_headers(sample_user.id))

    assert response.status_code == 200, response.text
    pending = response.json()["pending_suggestions"]
    assert len(pending) == 1
    assert pending[0]["type"] == coaching_suggestions.COACHING_OFFER
    assert pending[0]["parsed_data"]["signal_kind"] == "first_observation"


async def test_approve_seeds_the_observation_into_the_conversation(client, db, sample_user):
    await _seed_grounded(db, sample_user.id)
    items = (await client.get("/api/suggestions", headers=_headers(sample_user.id))).json()
    assert len(items) == 1
    observation = items[0]

    approved = await client.post(
        f"/api/suggestions/{observation['id']}/approve", headers=_headers(sample_user.id)
    )
    assert approved.status_code == 200, approved.text

    conversation = await client.get("/api/conversation", headers=_headers(sample_user.id))
    body = conversation.json()
    assert body["pending_suggestions"] == []
    assert body["messages"][-1]["role"] == "assistant"
    assert body["messages"][-1]["content"] == observation["body_text"]
