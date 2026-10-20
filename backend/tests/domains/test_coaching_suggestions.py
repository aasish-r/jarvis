"""Coaching bell items (#179): suggestion types, creators, ordering and expiry.

The coaching agenda is `Suggestion` rows — never notification kinds — so these
tests pin the wire shape in `parsed_data`, the deterministic creators/dedupe,
the bell order (check-back > candidate > offer > everything else), expiry, and
the materializers that turn a candidate into a promise and an offer into a
conversation seed.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.models import InputSource
from app.domains.coaching.models import Commitment
from app.domains.conversation.service import (
    get_or_create_active,
    list_messages,
    seed_coaching_message,
)
from app.domains.notifications.models import Notification
from app.domains.suggestions import coaching as coaching_suggestions
from app.domains.suggestions.models import Suggestion
from app.domains.suggestions.service import (
    approve_suggestion,
    count_pending,
    dismiss_suggestion,
    list_pending,
)

TODAY = datetime.now(UTC).date()


def _commitment(**overrides) -> Commitment:
    values = {
        "what": "Run twice this week",
        "origin": "conversation",
        "due_at": TODAY,
        "check_back_at": TODAY + timedelta(days=1),
        "status": "open",
    }
    values.update(overrides)
    return Commitment(**values)


@pytest.fixture
async def other_user(db):
    from app.core.models import User

    user = User(email="other@e.com", password_hash="x", name="Other")
    db.add(user)
    await db.flush()
    return user


# --- creators ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_check_back_shape_and_idempotency(db, sample_user):
    commitment = _commitment(user_id=sample_user.id, ref_type="task", ref_id="task-1")
    db.add(commitment)
    await db.flush()

    first = await coaching_suggestions.create_coaching_check_back(
        db, sample_user.id, commitment, today=TODAY
    )
    second = await coaching_suggestions.create_coaching_check_back(
        db, sample_user.id, commitment, today=TODAY
    )

    assert first is not None and second is not None
    assert first.id == second.id
    assert first.type == coaching_suggestions.COACHING_CHECK_BACK
    assert first.status == "pending"
    assert first.body_text == "You said “Run twice this week”. How did it go?"
    parsed = first.parsed_data
    assert parsed["commitment_id"] == commitment.id
    assert parsed["signal_kind"] == "commitment_due"
    assert parsed["expires_at"] == (TODAY + timedelta(days=1)).isoformat()
    assert parsed["allowed_outcomes"] == ["kept", "moved", "dropped"]
    assert parsed["one_tap_done"] is True
    assert parsed["delivery"] == "priority_bell"
    assert first.goal_id is None
    assert await count_pending(db, sample_user.id) == 1


@pytest.mark.asyncio
async def test_check_back_requires_an_open_commitment_owned_by_the_user(
    db, sample_user, other_user
):
    closed = _commitment(user_id=sample_user.id, status="kept")
    foreign = _commitment(user_id=other_user.id)
    db.add_all([closed, foreign])
    await db.flush()

    with pytest.raises(ValueError):
        await coaching_suggestions.create_coaching_check_back(db, sample_user.id, closed)
    with pytest.raises(ValueError):
        await coaching_suggestions.create_coaching_check_back(db, sample_user.id, foreign)


@pytest.mark.asyncio
async def test_candidate_dedupes_on_source_and_quote_while_pending(db, sample_user):
    source = InputSource(
        user_id=sample_user.id, type="journal", content="I should run more", date=TODAY
    )
    db.add(source)
    await db.flush()

    first = await coaching_suggestions.create_coaching_candidate(
        db,
        sample_user.id,
        input_source_id=source.id,
        quote="I should probably get back into running",
        what="get back into running",
        source_date=TODAY,
        today=TODAY,
    )
    second = await coaching_suggestions.create_coaching_candidate(
        db,
        sample_user.id,
        input_source_id=source.id,
        quote="I should probably get back into running",
        what="get back into running",
        source_date=TODAY,
        today=TODAY,
    )

    assert first is not None and second is not None
    assert first.id == second.id
    assert first.type == coaching_suggestions.COACHING_CANDIDATE
    assert first.body_text == (
        "You wrote: “I should probably get back into running” — did you mean that as a promise?"
    )
    assert first.parsed_data["signal_kind"] == "journal_candidate"
    assert first.parsed_data["expires_at"] == (TODAY + timedelta(days=14)).isoformat()
    assert first.input_source_id == source.id


@pytest.mark.asyncio
async def test_offer_dedupes_on_signal_identity(db, sample_user):
    first = await coaching_suggestions.create_coaching_offer(
        db,
        sample_user.id,
        signal_kind="plan_offer",
        ref_type="series",
        ref_id="series-1",
        what="run in the mornings",
        proposal="Move the evening runs to 07:00",
        body_text="Your week reads busy — run in the mornings so you don't miss them?",
        today=TODAY,
    )
    second = await coaching_suggestions.create_coaching_offer(
        db,
        sample_user.id,
        signal_kind="plan_offer",
        ref_type="series",
        ref_id="series-1",
        what="run in the mornings",
        proposal="Move the evening runs to 07:00",
        body_text="A different wording",
        today=TODAY,
    )

    assert first is not None and second is not None
    assert first.id == second.id
    assert first.type == coaching_suggestions.COACHING_OFFER
    assert first.parsed_data["expires_at"] == (TODAY + timedelta(days=7)).isoformat()


@pytest.mark.asyncio
async def test_pending_cap_returns_none_without_queueing(db, sample_user):
    created = []
    for index in range(coaching_suggestions.MAX_PENDING_COACHING):
        created.append(
            await coaching_suggestions.create_coaching_offer(
                db,
                sample_user.id,
                signal_kind="plan_offer",
                ref_type="goal",
                ref_id=f"goal-{index}",
                what="offer",
                body_text=f"Offer {index}?",
                today=TODAY,
            )
        )
    assert all(item is not None for item in created)

    overflow = await coaching_suggestions.create_coaching_offer(
        db,
        sample_user.id,
        signal_kind="plan_offer",
        ref_type="goal",
        ref_id="goal-overflow",
        what="offer",
        body_text="One too many?",
        today=TODAY,
    )
    assert overflow is None
    assert len(await list_pending(db, sample_user.id)) == coaching_suggestions.MAX_PENDING_COACHING


# --- ordering / expiry ------------------------------------------------------


@pytest.mark.asyncio
async def test_bell_order_is_check_back_then_candidate_then_offer_then_rest(db, sample_user):
    base = datetime(2026, 10, 20, 9, 0, tzinfo=None)
    rows = [
        Suggestion(
            user_id=sample_user.id,
            type="task",
            body_text="plain task suggestion",
            parsed_data={},
            created_at=base + timedelta(minutes=3),
        ),
        Suggestion(
            user_id=sample_user.id,
            type=coaching_suggestions.COACHING_OFFER,
            body_text="offer",
            parsed_data={"expires_at": (TODAY + timedelta(days=7)).isoformat()},
            created_at=base + timedelta(minutes=2),
        ),
        Suggestion(
            user_id=sample_user.id,
            type=coaching_suggestions.COACHING_CANDIDATE,
            body_text="candidate",
            parsed_data={"expires_at": (TODAY + timedelta(days=14)).isoformat()},
            created_at=base + timedelta(minutes=1),
        ),
        Suggestion(
            user_id=sample_user.id,
            type=coaching_suggestions.COACHING_CHECK_BACK,
            body_text="check-back",
            parsed_data={"expires_at": TODAY.isoformat()},
            created_at=base,
        ),
    ]
    db.add_all(rows)
    await db.flush()

    ordered = await list_pending(db, sample_user.id)
    assert [suggestion.type for suggestion in ordered] == [
        coaching_suggestions.COACHING_CHECK_BACK,
        coaching_suggestions.COACHING_CANDIDATE,
        coaching_suggestions.COACHING_OFFER,
        "task",
    ]


@pytest.mark.asyncio
async def test_expired_coaching_items_are_hidden_from_list_and_count(db, sample_user):
    fresh = Suggestion(
        user_id=sample_user.id,
        type=coaching_suggestions.COACHING_CANDIDATE,
        body_text="fresh",
        parsed_data={"expires_at": TODAY.isoformat()},
    )
    stale = Suggestion(
        user_id=sample_user.id,
        type=coaching_suggestions.COACHING_OFFER,
        body_text="stale",
        parsed_data={"expires_at": (TODAY - timedelta(days=1)).isoformat()},
    )
    plain = Suggestion(user_id=sample_user.id, type="task", body_text="plain", parsed_data={})
    db.add_all([fresh, stale, plain])
    await db.flush()

    listed = await list_pending(db, sample_user.id)
    assert {suggestion.id for suggestion in listed} == {fresh.id, plain.id}
    assert await count_pending(db, sample_user.id) == 2


@pytest.mark.asyncio
async def test_suggestions_are_user_scoped(db, sample_user, other_user):
    db.add(
        Suggestion(
            user_id=other_user.id,
            type=coaching_suggestions.COACHING_CANDIDATE,
            body_text="theirs",
            parsed_data={"expires_at": TODAY.isoformat()},
        )
    )
    await db.flush()

    assert await list_pending(db, sample_user.id) == []


# --- materializers ----------------------------------------------------------


@pytest.mark.asyncio
async def test_approving_candidate_creates_one_journal_commitment(db, sample_user):
    suggestion = Suggestion(
        user_id=sample_user.id,
        type=coaching_suggestions.COACHING_CANDIDATE,
        body_text="You wrote: “I should run more” — did you mean that as a promise?",
        parsed_data={
            "quote": "I should run more",
            "what": "run more",
            "source_date": TODAY.isoformat(),
            "expires_at": (TODAY + timedelta(days=14)).isoformat(),
        },
    )
    db.add(suggestion)
    await db.flush()

    result = await approve_suggestion(db, suggestion)

    assert suggestion.status == "approved"
    assert result["table"] == "coaching_commitments"
    commitment = await db.get(Commitment, result["id"])
    assert commitment is not None
    assert commitment.what == "run more"
    assert commitment.origin == "journal"
    assert commitment.source_quote == "I should run more"
    assert commitment.source_date == TODAY
    assert commitment.status == "open"
    # #176's default: ask the day after it was due, or tomorrow without a date.
    assert commitment.check_back_at == TODAY + timedelta(days=1)


@pytest.mark.asyncio
async def test_approving_offer_seeds_one_assistant_message(db, sample_user):
    suggestion = Suggestion(
        user_id=sample_user.id,
        type=coaching_suggestions.COACHING_OFFER,
        body_text="Your week reads busy — run in the mornings so you don't miss them?",
        parsed_data={
            "signal_kind": "plan_offer",
            "expires_at": (TODAY + timedelta(days=7)).isoformat(),
        },
    )
    db.add(suggestion)
    await db.flush()

    result = await approve_suggestion(db, suggestion)

    assert suggestion.status == "approved"
    assert result["table"] == "messages"
    conversation = await get_or_create_active(db, sample_user.id)
    messages = await list_messages(db, conversation.id)
    assert [(message.role, message.content) for message in messages] == [
        ("assistant", suggestion.body_text),
    ]


@pytest.mark.asyncio
async def test_check_back_is_not_approved(db, sample_user):
    commitment = _commitment(user_id=sample_user.id)
    db.add(commitment)
    await db.flush()
    suggestion = await coaching_suggestions.create_coaching_check_back(
        db, sample_user.id, commitment, today=TODAY
    )
    assert suggestion is not None

    with pytest.raises(ValueError):
        await approve_suggestion(db, suggestion)
    assert suggestion.status == "pending"


@pytest.mark.asyncio
async def test_dismissing_a_check_back_hides_it_without_resolving_the_promise(db, sample_user):
    commitment = _commitment(user_id=sample_user.id)
    db.add(commitment)
    await db.flush()
    suggestion = await coaching_suggestions.create_coaching_check_back(
        db, sample_user.id, commitment, today=TODAY
    )
    assert suggestion is not None

    await dismiss_suggestion(db, suggestion)

    assert suggestion.status == "dismissed"
    assert commitment.status == "open"
    assert await list_pending(db, sample_user.id) == []


@pytest.mark.asyncio
async def test_seed_helper_is_idempotent_while_question_is_last(db, sample_user):
    first = await seed_coaching_message(
        db,
        sample_user.id,
        content="You said “Run twice this week”. How did it go?",
        seed_kind=coaching_suggestions.COACHING_CHECK_BACK,
        seed_id="seed-1",
    )
    second = await seed_coaching_message(
        db,
        sample_user.id,
        content="You said “Run twice this week”. How did it go?",
        seed_kind=coaching_suggestions.COACHING_CHECK_BACK,
        seed_id="seed-1",
    )
    assert first.id == second.id
    conversation = await get_or_create_active(db, sample_user.id)
    assert len(await list_messages(db, conversation.id)) == 1


@pytest.mark.asyncio
async def test_coaching_actions_create_no_notification_rows(db, sample_user):
    source = InputSource(
        user_id=sample_user.id, type="journal", content="I should run more", date=TODAY
    )
    db.add(source)
    await db.flush()
    commitment = _commitment(user_id=sample_user.id)
    db.add(commitment)
    await db.flush()

    await coaching_suggestions.create_coaching_check_back(
        db, sample_user.id, commitment, today=TODAY
    )
    candidate = await coaching_suggestions.create_coaching_candidate(
        db,
        sample_user.id,
        input_source_id=source.id,
        quote="I should run more",
        what="run more",
        source_date=TODAY,
        today=TODAY,
    )
    offer = await coaching_suggestions.create_coaching_offer(
        db,
        sample_user.id,
        signal_kind="plan_offer",
        what="run in the mornings",
        body_text="Run in the mornings?",
        today=TODAY,
    )
    assert candidate is not None and offer is not None
    await approve_suggestion(db, candidate)
    await approve_suggestion(db, offer)

    notifications = (await db.execute(select(Notification))).scalars().all()
    assert notifications == []


@pytest.mark.asyncio
async def test_actor_and_bell_rank_helpers():
    assert coaching_suggestions.bell_rank("coaching_check_back") == 0
    assert coaching_suggestions.bell_rank("coaching_candidate") == 1
    assert coaching_suggestions.bell_rank("coaching_offer") == 2
    assert coaching_suggestions.bell_rank("task") == 3
    assert coaching_suggestions.is_coaching("coaching_check_back")
    assert not coaching_suggestions.is_coaching("task")

    stale = Suggestion(
        user_id="u",
        type="coaching_candidate",
        body_text="",
        parsed_data={"expires_at": "2026-10-19"},
    )
    assert coaching_suggestions.is_expired(stale, date(2026, 10, 20))
    assert not coaching_suggestions.is_expired(stale, date(2026, 10, 19))
    assert not coaching_suggestions.is_expired(
        Suggestion(user_id="u", type="task", body_text="", parsed_data={}), date(2026, 10, 20)
    )
