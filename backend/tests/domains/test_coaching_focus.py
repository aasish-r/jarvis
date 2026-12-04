"""Coaching on focus (#557 T6): focus patterns, this week's change, carry-in, lesson offer.

Behaviour tests at the coaching boundary: the detectors read mental's focus facts
and pause rows that the tests seed as plain records, and the routes are driven
through the HTTP client. No model is ever called.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.auth.service import create_token
from app.core.time import today as user_today
from app.core.time import week_span
from app.domains.coaching import focus
from app.domains.coaching.focus_models import PatternSource
from app.domains.coaching.review import answer_step, current_review, read_review
from app.domains.coaching.review_models import CoachBehaviourContract, CoachWeeklyReview
from app.domains.memory.models import Memory
from app.domains.mental.models import FocusPause
from app.domains.planner.models import TimeBlock
from app.domains.wellbeing.models import WellbeingDevice, WellbeingEvent

INSTAGRAM = "com.instagram.android"


@pytest.fixture(autouse=True)
async def _utc_owner(db, sample_user):
    """Pin the owner to UTC so clock times in these tests read as written."""
    sample_user.timezone = "UTC"
    await db.flush()


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(user_id)}"}


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


async def _block(db, user, start: datetime, minutes: int = 60, **overrides) -> TimeBlock:
    block = TimeBlock(
        user_id=user.id,
        title=overrides.pop("title", "Deep work"),
        block_type="focus",
        source="manual",
        starts_at=start,
        ends_at=start + timedelta(minutes=minutes),
        status=overrides.pop("status", "done"),
        **overrides,
    )
    db.add(block)
    await db.flush()
    return block


async def _device(db, user) -> WellbeingDevice:
    device = WellbeingDevice(user_id=user.id, name="Pixel", token_hash="x")
    db.add(device)
    await db.flush()
    return device


async def _use_app(db, user, device, package: str, start: datetime, minutes: int) -> None:
    for kind, at in (("app_focused", start), ("app_blurred", start + timedelta(minutes=minutes))):
        db.add(
            WellbeingEvent(
                user_id=user.id,
                device_id=device.id,
                event_type=kind,
                app_package=package,
                platform="android",
                occurred_at=at,
            )
        )
    await db.flush()


async def _use_site(db, user, device, domain: str, start: datetime, minutes: int) -> None:
    for kind, at in (("tab_focused", start), ("tab_blurred", start + timedelta(minutes=minutes))):
        db.add(
            WellbeingEvent(
                user_id=user.id,
                device_id=device.id,
                event_type=kind,
                domain=domain,
                platform="web",
                occurred_at=at,
            )
        )
    await db.flush()


async def _broken_block(db, user, device, start: datetime, package: str = INSTAGRAM) -> None:
    await _block(db, user, start)
    await _use_app(db, user, device, package, start + timedelta(minutes=10), 5)


async def _answer(db, user, device, at: datetime, theme: str, reason: str | None = None) -> None:
    db.add(
        FocusPause(
            user_id=user.id,
            device_id=device.id,
            occurred_at=at.replace(tzinfo=None),
            platform="android",
            app_package=INSTAGRAM,
            outcome="answered",
            answer=theme,
            theme=theme,
            reason=reason,
        )
    )
    await db.flush()


async def _seed_breaker(db, user, today: date) -> WellbeingDevice:
    """History from 20 days ago, then six recent blocks Instagram broke four of."""
    device = await _device(db, user)
    await _block(db, user, _at(today - timedelta(days=20), 9))
    for offset, broken in ((7, False), (6, True), (5, True), (4, True), (3, False), (2, True)):
        start = _at(today - timedelta(days=offset), 9)
        if broken:
            await _broken_block(db, user, device, start)
        else:
            await _block(db, user, start)
    return device


# --- the detectors (AC13) --------------------------------------------------------------


async def test_breaker_app_names_the_app_with_its_sample(db, sample_user):
    today = await user_today(db, sample_user.id)
    await _seed_breaker(db, sample_user, today)

    pattern = (await focus.focus_next(db, sample_user.id, today)).pattern

    assert pattern is not None
    assert pattern.statement == "Instagram broke 4 of your last 6 focus blocks."
    assert pattern.sample_size == 6
    assert pattern.source == PatternSource(
        kind="breaker_app", measure="app_breaks", subject="Instagram"
    )
    assert "Instagram" in pattern.proposed_change
    assert pattern.id == "focus_breaker_app:focus_app:Instagram"


async def test_breaker_app_stays_silent_below_its_minimum(db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    await _block(db, sample_user, _at(today - timedelta(days=20), 9))
    # Five recent blocks, all broken: below the six-block sample.
    for offset in range(2, 6):
        await _broken_block(db, sample_user, device, _at(today - timedelta(days=offset), 9))

    assert (await focus.focus_next(db, sample_user.id, today)).pattern is None


async def test_nothing_before_two_weeks_of_history(db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    for offset in range(1, 10):
        await _broken_block(db, sample_user, device, _at(today - timedelta(days=offset), 9))

    assert (await focus.focus_next(db, sample_user.id, today)).pattern is None
    assert await focus.detect_focus_patterns(db, sample_user.id, today) == []


async def test_timing_compares_clean_mornings_with_afternoons(db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    await _block(db, sample_user, _at(today - timedelta(days=20), 9))
    sites = ["reddit.com", "x.com", "news.ycombinator.com", "youtube.com", "bbc.co.uk", "imdb.com"]
    for offset, site in zip(range(2, 8), sites, strict=True):
        day = today - timedelta(days=offset)
        await _block(db, sample_user, _at(day, 9))
        await _block(db, sample_user, _at(day, 14))
        # A different site each time, so no single app broke them.
        await _use_site(db, sample_user, device, site, _at(day, 14, 10), 5)

    pattern = (await focus.focus_next(db, sample_user.id, today)).pattern

    assert pattern is not None
    # The history block twenty days ago was a clean morning too.
    assert pattern.statement == "Morning blocks clean 7 of 7; afternoon 0 of 6."
    assert pattern.sample_size == 13
    assert pattern.source == PatternSource(
        kind="timing", measure="clean_blocks", subject="afternoon"
    )


async def test_timing_needs_five_blocks_in_each_slot(db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    await _block(db, sample_user, _at(today - timedelta(days=20), 9))
    sites = ["reddit.com", "x.com", "news.ycombinator.com", "youtube.com"]
    for offset, site in zip(range(2, 6), sites, strict=True):
        day = today - timedelta(days=offset)
        await _block(db, sample_user, _at(day, 9))
        await _block(db, sample_user, _at(day, 14))
        await _use_site(db, sample_user, device, site, _at(day, 14, 10), 5)

    detections = await focus.detect_focus_patterns(db, sample_user.id, today)

    assert [d for d in detections if d.pattern.source.kind == "timing"] == []


async def test_pause_theme_names_the_top_theme_in_the_owners_words(db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    await _block(db, sample_user, _at(today - timedelta(days=20), 9))
    for hour in range(5):
        await _answer(
            db,
            sample_user,
            device,
            _at(today - timedelta(days=2), 9 + hour),
            "not sure how to start",
            "unclear",
        )
    for index, theme in enumerate(
        ["bored", "waiting on Arun", "a message", "bored", "news", "music", "bored"]
    ):
        await _answer(db, sample_user, device, _at(today - timedelta(days=3), 8 + index), theme)

    pattern = (await focus.focus_next(db, sample_user.id, today)).pattern

    assert pattern is not None
    assert pattern.statement == "5 of your 12 answers at the pause: “not sure how to start”."
    assert pattern.sample_size == 12
    assert pattern.source.kind == "pause_theme"
    assert pattern.source.measure == "theme_answers"
    assert pattern.reason is not None and pattern.reason.value == "unclear"
    assert pattern.proposed_change == "Before each block, write the first small step on the task."


async def test_pause_theme_is_silent_below_ten_answers(db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    await _block(db, sample_user, _at(today - timedelta(days=20), 9))
    for hour in range(9):
        await _answer(db, sample_user, device, _at(today - timedelta(days=2), 8 + hour), "stuck")

    assert (await focus.focus_next(db, sample_user.id, today)).pattern is None


async def test_focus_patterns_are_on_the_signal_reads():
    from app.domains.coaching.reads import SIGNAL_READS

    assert focus.focus_pattern_read in SIGNAL_READS


# --- carry-in (AC13, AC12) -------------------------------------------------------------


async def test_accept_carries_the_pattern_into_the_coming_review(client, db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _seed_breaker(db, sample_user, today)
    headers = _headers(sample_user.id)
    pattern = (await client.get("/api/coaching/focus/next", headers=headers)).json()["pattern"]

    res = await client.post(
        "/api/coaching/focus/next/accept", headers=headers, json={"pattern_id": pattern["id"]}
    )

    assert res.status_code == 200
    body = res.json()
    # The review the Weekly review opens by default (last week's but on Sunday).
    monday = focus.default_review_week(today)
    assert body["week_start"] == monday.isoformat()
    assert body["pattern"]["statement"] == "Instagram broke 4 of your last 6 focus blocks."

    row = (
        await db.execute(select(CoachWeeklyReview).where(CoachWeeklyReview.week_start == monday))
    ).scalar_one()
    # Only the pattern is stored: the numbers wait for the weekly moment.
    assert row.numbers is None
    assert row.pattern["carried"] is True

    # Another broken block before the review: the carried numbers move with it.
    await _broken_block(db, sample_user, device, _at(today - timedelta(days=1), 9))
    draft = await read_review(db, sample_user.id, week_start=monday)
    assert draft is not None
    assert draft.pattern.statement == "Instagram broke 5 of your last 6 focus blocks."
    assert draft.pattern.source.kind == "breaker_app"
    # Suggested for step 3, never reported as the chosen change.
    assert draft.suggested_change == body["pattern"]["proposed_change"]
    assert draft.change is None
    assert draft.numbers is not None

    # Starting the review stores its numbers; step 2 confirms the pattern; step 3 suggested.
    started = await current_review(db, sample_user.id, week_start=monday)
    assert started.numbers is not None and row.numbers is not None
    await answer_step(db, sample_user.id, monday, 1, {})
    at_three = await answer_step(db, sample_user.id, monday, 2, {})
    assert at_three.step == 3
    assert "carried" not in row.pattern
    assert at_three.pattern.statement == "Instagram broke 5 of your last 6 focus blocks."
    assert at_three.change is None
    assert at_three.suggested_change == body["pattern"]["proposed_change"]

    # Once step 3 is answered the change is the owner's and the suggestion goes away.
    at_four = await answer_step(db, sample_user.id, monday, 3, {"change": "Phone in a drawer"})
    assert at_four.change == "Phone in a drawer"
    assert at_four.suggested_change is None


async def test_accept_a_why_theme(client, db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    for hour in range(6):
        await _answer(
            db,
            sample_user,
            device,
            _at(today - timedelta(days=2), 8 + hour),
            "Needed a break",
            "capacity",
        )
    for hour in range(6):
        await _answer(db, sample_user, device, _at(today - timedelta(days=3), 8 + hour), "bored")

    res = await client.post(
        "/api/coaching/focus/next/accept",
        headers=_headers(sample_user.id),
        json={"theme": "needed a break"},
    )

    assert res.status_code == 200
    pattern = res.json()["pattern"]
    assert pattern["source"] == {
        "kind": "pause_theme",
        "measure": "theme_answers",
        "subject": "Needed a break",
    }
    assert pattern["statement"] == "6 of your 12 answers at the pause: “Needed a break”."
    assert pattern["reason"] == "capacity"
    assert res.json()["week_start"] == focus.default_review_week(today).isoformat()
    draft = await read_review(db, sample_user.id, week_start=focus.default_review_week(today))
    assert draft.pattern.statement == pattern["statement"]
    assert draft.suggested_change == pattern["proposed_change"]
    assert draft.change is None


async def test_accept_unknown_pattern_or_theme_is_404_and_empty_is_422(client, db, sample_user):
    headers = _headers(sample_user.id)

    unknown = await client.post(
        "/api/coaching/focus/next/accept", headers=headers, json={"pattern_id": "focus:timing"}
    )
    theme = await client.post(
        "/api/coaching/focus/next/accept", headers=headers, json={"theme": "never said"}
    )
    empty = await client.post("/api/coaching/focus/next/accept", headers=headers, json={})

    assert (unknown.status_code, theme.status_code, empty.status_code) == (404, 404, 422)


async def test_accept_after_the_default_review_passed_step_two_goes_to_the_next(db, sample_user):
    today = await user_today(db, sample_user.id)
    await _seed_breaker(db, sample_user, today)
    monday = focus.default_review_week(today)
    db.add(CoachWeeklyReview(user_id=sample_user.id, week_start=monday, step=4, numbers={}))
    await db.flush()

    accepted = await focus.accept_focus_next(
        db, sample_user.id, today, pattern_id="focus_breaker_app:focus_app:Instagram"
    )

    assert accepted.week_start == monday + timedelta(days=7)


async def test_accept_lands_in_the_review_the_owner_is_walked_through(db, sample_user):
    """The Weekly review opened with no week (the chat's follow-up) shows it at step 2."""
    today = await user_today(db, sample_user.id)
    await _seed_breaker(db, sample_user, today)
    # A started default review still at step 2 takes the pattern in place of its own.
    monday = focus.default_review_week(today)
    await current_review(db, sample_user.id)
    await answer_step(db, sample_user.id, monday, 1, {})

    accepted = await focus.accept_focus_next(
        db, sample_user.id, today, pattern_id="focus_breaker_app:focus_app:Instagram"
    )

    assert accepted.week_start == monday
    opened = await current_review(db, sample_user.id)
    assert opened.week_start == monday
    assert opened.step == 2
    assert opened.pattern.statement == "Instagram broke 4 of your last 6 focus blocks."
    assert opened.suggested_change == accepted.pattern.proposed_change
    assert opened.change is None


async def test_a_theme_the_card_shows_for_this_week_carries_in(client, db, sample_user):
    """Answers given today: the 28 days up to yesterday hold none, the card's week does."""
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    for minute in range(6):
        await _answer(db, sample_user, device, _at(today, 0, minute), "Needed a break")
    for minute in range(4):
        await _answer(db, sample_user, device, _at(today, 0, 10 + minute), "bored")

    res = await client.post(
        "/api/coaching/focus/next/accept",
        headers=_headers(sample_user.id),
        json={"theme": "Needed a break", "start": today.isoformat(), "period": "week"},
    )

    assert res.status_code == 200
    assert res.json()["pattern"]["statement"] == (
        "6 of your 10 answers at the pause: “Needed a break”."
    )


async def test_a_theme_the_card_shows_for_a_past_month_carries_in(client, db, sample_user):
    today = await user_today(db, sample_user.id)
    month = (today.replace(day=1) - timedelta(days=40)).replace(day=1)
    device = await _device(db, sample_user)
    for hour in range(7):
        await _answer(db, sample_user, device, _at(month + timedelta(days=2), 8 + hour), "stuck")
    for hour in range(3):
        await _answer(db, sample_user, device, _at(month + timedelta(days=3), 8 + hour), "news")

    res = await client.post(
        "/api/coaching/focus/next/accept",
        headers=_headers(sample_user.id),
        json={"theme": "stuck", "start": month.isoformat(), "period": "month"},
    )

    assert res.status_code == 200
    assert res.json()["pattern"]["statement"] == "7 of your 10 answers at the pause: “stuck”."


async def test_an_explicitly_chosen_theme_needs_no_minimum(db, sample_user):
    today = await user_today(db, sample_user.id)
    device = await _device(db, sample_user)
    for minute in range(3):
        await _answer(db, sample_user, device, _at(today, 0, minute), "stuck", "unclear")
    await _answer(db, sample_user, device, _at(today, 0, 5), "bored")

    accepted = await focus.accept_focus_next(db, sample_user.id, today, theme="Stuck")

    assert accepted.pattern.statement == "3 of your 4 answers at the pause: “stuck”."
    assert accepted.pattern.reason is not None and accepted.pattern.reason.value == "unclear"


# --- raise state and consent (Wave 2 review) -------------------------------------------


async def _signal_states(db, user_id: str) -> int:
    from app.domains.coaching.models import CoachingSignalState

    return len(
        (
            await db.execute(
                select(CoachingSignalState).where(CoachingSignalState.user_id == user_id)
            )
        )
        .scalars()
        .all()
    )


async def test_next_to_try_ignores_a_raise_cooldown_and_never_writes(client, db, sample_user):
    from app.domains.coaching.models import CoachingSignalState

    today = await user_today(db, sample_user.id)
    await _seed_breaker(db, sample_user, today)
    # The chat opener raised it a moment ago: its cooldown runs there, not on the page.
    db.add(
        CoachingSignalState(
            user_id=sample_user.id,
            kind=focus.BREAKER_KIND,
            ref_type="focus_app",
            ref_id="Instagram",
            last_raised_at=datetime.now(UTC).replace(tzinfo=None),
            raised_count=1,
        )
    )
    await db.flush()

    res = await client.get("/api/coaching/focus/next", headers=_headers(sample_user.id))

    assert res.status_code == 200
    assert res.json()["pattern"]["statement"] == "Instagram broke 4 of your last 6 focus blocks."
    assert await _signal_states(db, sample_user.id) == 1
    # The review's step 2 offers it too, and starting the review writes no signal state.
    draft = await current_review(db, sample_user.id, week_start=week_span(today)[0])
    assert draft.pattern.statement == "Instagram broke 4 of your last 6 focus blocks."
    assert await _signal_states(db, sample_user.id) == 1


async def test_a_page_read_writes_no_signal_state(client, db, sample_user):
    today = await user_today(db, sample_user.id)
    await _seed_breaker(db, sample_user, today)

    res = await client.get("/api/coaching/focus/next", headers=_headers(sample_user.id))

    assert res.json()["pattern"] is not None
    assert await _signal_states(db, sample_user.id) == 0


async def test_no_focus_pattern_anywhere_without_calendar_consent(client, db, sample_user):
    from app.domains.coaching.context import coach_context
    from app.domains.settings.service import get_or_create, update_settings

    today = await user_today(db, sample_user.id)
    await _seed_breaker(db, sample_user, today)
    settings = await get_or_create(db, sample_user.id)
    await update_settings(db, settings, {"coach_sources": {"calendar_timetable": False}})
    headers = _headers(sample_user.id)

    next_res = await client.get("/api/coaching/focus/next", headers=headers)
    accept = await client.post(
        "/api/coaching/focus/next/accept",
        headers=headers,
        json={"pattern_id": "focus_breaker_app:focus_app:Instagram"},
    )
    draft = await current_review(db, sample_user.id, week_start=week_span(today)[0])
    read = await focus.focus_pattern_read(await coach_context(db, sample_user.id, today=today))

    assert next_res.json()["pattern"] is None
    assert accept.status_code == 404
    assert draft.pattern is not None and draft.pattern.source.kind != "breaker_app"
    assert read == ()


# --- suppression, theme period, rollover, consent after a carry (Wave 3 review) ---------


async def test_a_pattern_the_owner_silenced_stays_off_the_page_and_the_review(
    client, db, sample_user
):
    from app.domains.coaching.models import CoachingSignalState

    today = await user_today(db, sample_user.id)
    await _seed_breaker(db, sample_user, today)
    # "Not now" in chat (or two ignores) silenced it for a while.
    db.add(
        CoachingSignalState(
            user_id=sample_user.id,
            kind=focus.BREAKER_KIND,
            ref_type="focus_app",
            ref_id="Instagram",
            suppressed_until=(datetime.now(UTC) + timedelta(days=7)).replace(tzinfo=None),
        )
    )
    await db.flush()

    res = await client.get("/api/coaching/focus/next", headers=_headers(sample_user.id))
    draft = await current_review(db, sample_user.id, week_start=week_span(today)[0])

    assert res.json()["pattern"] is None
    assert draft.pattern is not None and draft.pattern.source.kind != "breaker_app"


async def test_a_carried_theme_keeps_the_numbers_of_the_period_it_came_from(
    client, db, sample_user
):
    """Carried from a past month, the review recounts over that month, not the last 28 days."""
    today = await user_today(db, sample_user.id)
    month = (today.replace(day=1) - timedelta(days=40)).replace(day=1)
    device = await _device(db, sample_user)
    for hour in range(7):
        await _answer(db, sample_user, device, _at(month + timedelta(days=2), 8 + hour), "stuck")
    for hour in range(3):
        await _answer(db, sample_user, device, _at(month + timedelta(days=3), 8 + hour), "news")
    # Recent answers that would give other numbers over the last 28 days.
    for minute in range(2):
        await _answer(db, sample_user, device, _at(today - timedelta(days=2), 9, minute), "stuck")

    res = await client.post(
        "/api/coaching/focus/next/accept",
        headers=_headers(sample_user.id),
        json={"theme": "stuck", "start": month.isoformat(), "period": "month"},
    )
    opened = await current_review(
        db, sample_user.id, week_start=date.fromisoformat(res.json()["week_start"])
    )

    assert opened.pattern.statement == "7 of your 10 answers at the pause: “stuck”."


async def test_a_carry_not_yet_walked_through_follows_to_sundays_review(db, sample_user):
    """Carried into last week's review on a weekday; Sunday opens this week's, which takes it."""
    today = await user_today(db, sample_user.id)
    await _seed_breaker(db, sample_user, today)
    this_monday = week_span(today)[0]
    last_monday = this_monday - timedelta(days=7)
    db.add(CoachWeeklyReview(user_id=sample_user.id, week_start=last_monday, step=1))
    await db.flush()
    pattern = await focus.find_pattern(
        db, sample_user.id, today, pattern_id="focus_breaker_app:focus_app:Instagram"
    )
    assert pattern is not None
    await focus.carry_into_review(db, sample_user.id, last_monday + timedelta(days=12), pattern)

    sunday = await current_review(db, sample_user.id, week_start=this_monday)
    earlier = await read_review(db, sample_user.id, week_start=last_monday)

    assert sunday.pattern.statement == "Instagram broke 4 of your last 6 focus blocks."
    assert sunday.suggested_change == pattern.proposed_change
    # Moved, not copied: last week's review no longer holds it as a live carry.
    row = (
        await db.execute(
            select(CoachWeeklyReview).where(
                CoachWeeklyReview.user_id == sample_user.id,
                CoachWeeklyReview.week_start == last_monday,
            )
        )
    ).scalar_one()
    assert not row.pattern.get("carried")
    assert earlier is not None


async def test_turning_consent_off_after_a_carry_drops_it_from_the_review(client, db, sample_user):
    from app.domains.settings.service import get_or_create, update_settings

    today = await user_today(db, sample_user.id)
    device = await _seed_breaker(db, sample_user, today)
    for minute in range(3):
        await _answer(db, sample_user, device, _at(today, 0, minute), "stuck")
    accepted = await focus.accept_focus_next(
        db, sample_user.id, today, pattern_id="focus_breaker_app:focus_app:Instagram"
    )
    settings = await get_or_create(db, sample_user.id)
    await update_settings(db, settings, {"coach_sources": {"calendar_timetable": False}})

    draft = await current_review(db, sample_user.id, week_start=accepted.week_start)
    theme = await client.post(
        "/api/coaching/focus/next/accept",
        headers=_headers(sample_user.id),
        json={"theme": "stuck", "start": today.isoformat(), "period": "week"},
    )

    assert draft.pattern is not None and draft.pattern.source.kind != "breaker_app"
    assert draft.suggested_change is None
    assert theme.status_code == 404
    assert "Calendar and timetable" in theme.json()["detail"]


# --- this week's change (AC4) ----------------------------------------------------------

# Mon 2026-06-15 .. Sun 06-21 is "this week"; the reviewed week is Mon 06-08 .. Sun 06-14.
THIS_MONDAY = date(2026, 6, 15)
REVIEWED = date(2026, 6, 8)
THURSDAY = date(2026, 6, 18)
THURSDAY_NOON = datetime(2026, 6, 18, 12, 0, tzinfo=UTC)


async def _contract(db, user, reviewed: date, behaviour: str = "Phone in the drawer") -> None:
    db.add(
        CoachBehaviourContract(
            user_id=user.id,
            week_start=reviewed,
            behaviour=behaviour,
            anchor="When I sit down at my desk",
            bad_day_minimum="The first ten minutes",
            if_then="If I reach for it, I put it back and write the next step",
        )
    )
    await db.flush()


async def test_no_change_this_week_is_a_quiet_empty_state(client, db, sample_user):
    res = await client.get("/api/coaching/focus/change", headers=_headers(sample_user.id))

    assert res.status_code == 200
    body = res.json()
    today = await user_today(db, sample_user.id)
    assert body["week_start"] == week_span(today)[0].isoformat()
    assert body["change"] is None
    assert body["statement"] is None


async def test_change_from_a_timing_pattern_compares_clean_afternoon_blocks(db, sample_user):
    await _contract(db, sample_user, REVIEWED)
    db.add(
        CoachWeeklyReview(
            user_id=sample_user.id,
            week_start=REVIEWED,
            step=5,
            pattern={
                "statement": "Morning blocks clean 9 of 11; afternoon 3 of 9.",
                "sample_size": 20,
                "source": {"kind": "timing", "measure": "clean_blocks", "subject": "afternoon"},
            },
        )
    )
    device = await _device(db, sample_user)
    # Reviewed week: 1 of 3 afternoon blocks clean (the morning block does not count).
    await _block(db, sample_user, _at(date(2026, 6, 8), 14))
    await _broken_block(db, sample_user, device, _at(date(2026, 6, 9), 14))
    await _broken_block(db, sample_user, device, _at(date(2026, 6, 10), 14))
    await _block(db, sample_user, _at(date(2026, 6, 10), 9))
    # This week so far: 2 of 2 clean; the block from 13:00 Thursday has not begun.
    await _block(db, sample_user, _at(date(2026, 6, 15), 14))
    await _block(db, sample_user, _at(date(2026, 6, 16), 15))
    await _block(db, sample_user, _at(date(2026, 6, 18), 13))
    # The contract from two weeks back is not this week's change.
    await _contract(db, sample_user, REVIEWED - timedelta(days=7), "Something older")

    out = await focus.focus_change(db, sample_user.id, THURSDAY, now=THURSDAY_NOON)

    assert out.week_start == THIS_MONDAY
    assert out.started_on == THIS_MONDAY
    assert out.change is not None
    assert out.change.behaviour == "Phone in the drawer"
    assert out.change.bad_day_minimum == "The first ten minutes"
    assert out.source == PatternSource(kind="timing", measure="clean_blocks", subject="afternoon")
    assert (out.before.count, out.before.of, out.before.days) == (1, 3, 7)
    assert (out.since.count, out.since.of, out.since.days) == (2, 2, 4)
    assert out.statement == "afternoon blocks clean: 1 of 3 before, 2 of 2 since"


async def test_a_freely_typed_change_compares_in_focus_opens_and_minutes(db, sample_user):
    await _contract(db, sample_user, REVIEWED)
    device = await _device(db, sample_user)
    await _broken_block(db, sample_user, device, _at(date(2026, 6, 9), 9))
    await _broken_block(db, sample_user, device, _at(date(2026, 6, 11), 9))
    await _broken_block(db, sample_user, device, _at(date(2026, 6, 16), 9))
    # Outside focus is never distraction, before or since.
    await _use_app(db, sample_user, device, INSTAGRAM, _at(date(2026, 6, 16), 20), 30)

    out = await focus.focus_change(db, sample_user.id, THURSDAY, now=THURSDAY_NOON)

    assert out.source.measure == "in_focus_distraction"
    assert (out.before.count, out.before.minutes, out.before.of) == (2, 10, None)
    assert (out.since.count, out.since.minutes) == (1, 5)
    assert out.statement == (
        "opens during focus: 2 (10 min) in 7 days before, 1 (5 min) in 4 days since"
    )


# --- the lesson offer (AC17) -----------------------------------------------------------

# The review of Mon 06-15 closes the week the change set in the 06-08 review ran.
SUNDAY = date(2026, 6, 21)
SUNDAY_EVENING = datetime(2026, 6, 21, 19, 0, tzinfo=UTC)


async def _held_week(db, user) -> None:
    device = await _device(db, user)
    await _contract(db, user, REVIEWED)
    for day in (8, 9, 10, 11):
        await _broken_block(db, user, device, _at(date(2026, 6, day), 9))
    await _broken_block(db, user, device, _at(date(2026, 6, 16), 9))
    await _block(db, user, _at(date(2026, 6, 17), 9))


async def test_a_change_that_held_offers_a_lesson(db, sample_user):
    await _held_week(db, sample_user)

    offer = await focus.lesson_offer(db, sample_user.id, THIS_MONDAY, SUNDAY, now=SUNDAY_EVENING)

    assert offer is not None
    assert offer.text == "For focus, this works: Phone in the drawer."
    assert offer.quote == (
        "opens during focus: 4 (20 min) in 7 days before, 1 (5 min) in 7 days since"
    )


async def test_no_lesson_offer_when_the_change_did_not_hold(db, sample_user):
    device = await _device(db, sample_user)
    await _contract(db, sample_user, REVIEWED)
    await _broken_block(db, sample_user, device, _at(date(2026, 6, 9), 9))
    await _broken_block(db, sample_user, device, _at(date(2026, 6, 16), 9))
    await _broken_block(db, sample_user, device, _at(date(2026, 6, 17), 9))

    assert (
        await focus.lesson_offer(db, sample_user.id, THIS_MONDAY, SUNDAY, now=SUNDAY_EVENING)
        is None
    )


async def test_no_lesson_offer_once_the_lesson_is_saved(db, sample_user):
    await _held_week(db, sample_user)
    db.add(
        Memory(
            user_id=sample_user.id,
            text="For focus, this works: Phone in the drawer.",
            kind="lesson",
            domain="planning",
            category="other",
        )
    )
    await db.flush()

    assert (
        await focus.lesson_offer(db, sample_user.id, THIS_MONDAY, SUNDAY, now=SUNDAY_EVENING)
        is None
    )


async def test_no_lesson_offer_without_a_change(db, sample_user):
    assert (
        await focus.lesson_offer(db, sample_user.id, THIS_MONDAY, SUNDAY, now=SUNDAY_EVENING)
        is None
    )


async def test_keeping_the_lesson_ties_it_to_the_review(db, sample_user):
    """The server recomputes the offer and records where the lesson was saved."""
    await _held_week(db, sample_user)
    review = CoachWeeklyReview(user_id=sample_user.id, week_start=THIS_MONDAY, step=1)
    db.add(review)
    await db.flush()

    memory = await focus.keep_lesson(db, sample_user.id, THIS_MONDAY, SUNDAY, now=SUNDAY_EVENING)

    assert (memory.text, memory.kind, memory.domain) == (
        "For focus, this works: Phone in the drawer.",
        "lesson",
        "planning",
    )
    assert (memory.source_ref_type, memory.source_ref_id) == ("coach_weekly_review", review.id)
    # Once saved, the offer is gone and keeping it again is refused.
    with pytest.raises(ValueError):
        await focus.keep_lesson(db, sample_user.id, THIS_MONDAY, SUNDAY, now=SUNDAY_EVENING)
