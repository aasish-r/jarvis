"""The Focus page's week/month read and the target offer (#557 T2)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import event, select

from app.core.auth.service import create_token
from app.domains.memory.models import Memory
from app.domains.mental import focus_week
from app.domains.mental.models import FocusPause
from app.domains.mental.schemas import FocusTargetAcceptRequest
from app.domains.planner.models import SessionFeedback, TimeBlock
from app.domains.wellbeing.models import WellbeingDevice, WellbeingEvent, WellbeingTrackedDomain

# Mon 2026-06-15 .. Sun 06-21; the previous week is Mon 06-08 .. Sun 06-14.
THURSDAY_NOON = datetime(2026, 6, 18, 12, 0, tzinfo=UTC)
MONDAY_NEXT = datetime(2026, 6, 22, 10, 0, tzinfo=UTC)


def _at(day: int, hour: int, minute: int = 0, month: int = 6) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


@pytest.fixture(autouse=True)
async def _utc_owner(db, sample_user):
    """Pin the owner to UTC so clock times in these tests read as written."""
    sample_user.timezone = "UTC"
    await db.flush()


async def _block(db, user, start: datetime, minutes: int = 60, **overrides) -> TimeBlock:
    block = TimeBlock(
        user_id=user.id,
        title=overrides.pop("title", "Deep work"),
        block_type=overrides.pop("block_type", "focus"),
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
    device = WellbeingDevice(user_id=user.id, name="Chrome", token_hash="x")
    db.add(device)
    await db.flush()
    return device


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


# Rules in these tests were set well before the June weeks they are judged on.
RULE_SET = datetime(2026, 1, 5, 9, 0)


async def _rule(db, user, text: str, **overrides) -> Memory:
    memory = Memory(
        user_id=user.id,
        text=text,
        kind=overrides.pop("kind", "rule"),
        domain=overrides.pop("domain", "planning"),
        category="other",
        created_at=overrides.pop("created_at", RULE_SET),
        updated_at=overrides.pop("updated_at", RULE_SET),
        **overrides,
    )
    db.add(memory)
    await db.flush()
    return memory


async def _day(db, user, day: date, now=THURSDAY_NOON):
    return await focus_week.get_focus_day(db, user.id, day, now=now)


async def _week(db, user, start: date, period="week", now=THURSDAY_NOON):
    return await focus_week.get_focus_week(db, user.id, start, period, now=now)


# --- AC3: five figures, each against the previous period of the same days --------


async def test_figures_compare_the_same_days_of_the_previous_period(db, sample_user):
    await _rule(db, sample_user, "Focus for 2 hours a day")
    device = await _device(db, sample_user)
    # This week so far (Mon-Thu): Mon 120 focused min (hit), Tue 60 min with 15 slipped.
    await _block(db, sample_user, _at(15, 9), 120)
    tuesday = await _block(db, sample_user, _at(16, 9), 60)
    await _use_site(db, sample_user, device, "reddit.com", _at(16, 9, 10), 15)
    db.add(SessionFeedback(user_id=sample_user.id, time_block_id=tuesday.id, focus_rating=4))
    # Previous Mon-Thu: Mon 60 min, Wed 120 min (hit), rated 2; Friday is NOT the same days.
    await _block(db, sample_user, _at(8, 9), 60)
    wed = await _block(db, sample_user, _at(10, 9), 120)
    db.add(SessionFeedback(user_id=sample_user.id, time_block_id=wed.id, focus_rating=2))
    await _block(db, sample_user, _at(12, 9), 240)
    await db.flush()

    response = await _week(db, sample_user, date(2026, 6, 17))

    figures = response.figures
    assert (response.start, response.end) == (date(2026, 6, 15), date(2026, 6, 21))
    assert (response.previous_start, response.previous_end) == (date(2026, 6, 8), date(2026, 6, 14))
    assert figures.focused_minutes.value == 120 + 45
    assert figures.focused_minutes.previous == 60 + 120
    assert figures.focused_minutes.change == (120 + 45) - (60 + 120)
    assert figures.target_minutes == 120
    assert (figures.target_days_hit.value, figures.target_days_hit.previous) == (1, 1)
    assert figures.target_days == 4
    assert (figures.in_focus_opens.value, figures.in_focus_opens.previous) == (1, 0)
    assert figures.avg_focus_rating.value == 4
    assert figures.avg_focus_rating.previous == 2
    assert figures.avg_focus_rating.change == 2


async def test_rating_has_no_value_when_nobody_checked_in(db, sample_user):
    await _block(db, sample_user, _at(15, 9))

    figures = (await _week(db, sample_user, date(2026, 6, 15))).figures

    assert figures.avg_focus_rating.value is None
    assert figures.avg_focus_rating.change is None
    assert figures.target_minutes is None
    assert figures.target_days == 0


async def test_follow_through_is_done_and_dropped_counts(db, sample_user):
    await _block(db, sample_user, _at(15, 9), status="done")
    await _block(db, sample_user, _at(16, 9), status="done")
    await _block(db, sample_user, _at(17, 9), status="cancelled")
    await _block(db, sample_user, _at(8, 9), status="cancelled")
    await _block(db, sample_user, _at(9, 9), status="cancelled")
    await _block(db, sample_user, _at(15, 14), block_type="meeting", status="cancelled")

    follow = (await _week(db, sample_user, date(2026, 6, 15))).figures.follow_through

    assert follow.model_dump() == {
        "done": 2,
        "dropped": 1,
        "previous_done": 0,
        "previous_dropped": 2,
    }


async def test_a_month_compares_the_same_day_numbers_of_the_previous_month(db, sample_user):
    await _block(db, sample_user, _at(30, 9, month=5), 60)
    await _block(db, sample_user, _at(31, 9, month=5), 60)
    await _block(db, sample_user, _at(30, 9), 90)

    response = await _week(db, sample_user, date(2026, 6, 10), "month", now=_at(5, 9, month=7))

    assert (response.start, response.end) == (date(2026, 6, 1), date(2026, 6, 30))
    assert (response.previous_start, response.previous_end) == (date(2026, 5, 1), date(2026, 5, 31))
    assert len(response.days) == 30
    assert response.figures.focused_minutes.value == 90
    # June has 30 days: May 31 is not one of the same days.
    assert response.figures.focused_minutes.previous == 60


# --- AC5 / AC6: one day column set; distraction only inside focus ---------------


async def test_distraction_is_in_block_only_and_outside_use_is_neutral(db, sample_user):
    device = await _device(db, sample_user)
    await _block(db, sample_user, _at(16, 9), 60)
    # Inside the block: 20 minutes of YouTube (web) and 10 of the Android app.
    await _use_site(db, sample_user, device, "youtube.com", _at(16, 9, 5), 20)
    await _use_app(db, sample_user, device, "com.google.android.youtube", _at(16, 9, 30), 10)
    # Outside: 40 minutes of Reddit that evening, and 30 of YouTube.
    await _use_site(db, sample_user, device, "reddit.com", _at(16, 20), 25)
    await _use_site(db, sample_user, device, "reddit.com", _at(16, 21), 15)
    await _use_site(db, sample_user, device, "youtube.com", _at(16, 22), 30)
    # Previous week, outside focus: 10 minutes of Reddit.
    await _use_site(db, sample_user, device, "reddit.com", _at(9, 20), 10)

    response = await _week(db, sample_user, date(2026, 6, 15))

    tuesday = next(day for day in response.days if day.day == date(2026, 6, 16))
    assert (tuesday.in_focus_opens, tuesday.in_focus_minutes) == (2, 30)
    assert (tuesday.outside_opens, tuesday.outside_minutes) == (3, 70)
    assert tuesday.focused_min == 30 and tuesday.planned_min == 60
    in_focus = {row.label: row for row in response.in_focus_apps}
    assert list(in_focus) == ["YouTube"]  # web + Android are one app
    assert (in_focus["YouTube"].opens, in_focus["YouTube"].minutes) == (2, 30)
    outside = {row.label: row for row in response.outside_apps}
    assert set(outside) == {"reddit.com", "YouTube"}
    assert (outside["reddit.com"].opens, outside["reddit.com"].minutes) == (2, 40)
    assert (outside["reddit.com"].previous_opens, outside["reddit.com"].previous_minutes) == (1, 10)
    totals = response.outside_totals
    assert (totals.opens, totals.minutes) == (3, 70)
    assert (totals.previous_opens, totals.previous_minutes) == (1, 10)
    # Outside use never lands in the distraction figures.
    assert response.figures.in_focus_opens.value == 2


async def test_app_use_with_no_focus_block_is_never_distraction(db, sample_user):
    device = await _device(db, sample_user)
    await _use_app(db, sample_user, device, "com.instagram.android", _at(16, 21), 25)
    await _block(db, sample_user, _at(16, 9), 60, status="cancelled")
    await _use_site(db, sample_user, device, "reddit.com", _at(16, 9, 10), 10)

    response = await _week(db, sample_user, date(2026, 6, 15))

    assert response.in_focus_apps == []
    assert response.figures.in_focus_opens.value == 0
    assert all(day.in_focus_minutes == 0 and day.in_focus_opens == 0 for day in response.days)
    # A dropped block is not a focus window: its hour is neutral too.
    assert response.outside_totals.minutes == 35
    assert response.outside_totals.opens == 2


async def test_days_after_today_are_marked_future(db, sample_user):
    response = await _week(db, sample_user, date(2026, 6, 15))

    assert [day.future for day in response.days] == [False] * 4 + [True] * 3
    assert response.today == date(2026, 6, 18)


# --- The Day view (focus-day) ---------------------------------------------------------------------


async def test_today_rows_carry_breaker_first_slip_check_in_and_ribbon(db, sample_user):
    device = await _device(db, sample_user)
    clean = await _block(db, sample_user, _at(18, 8), 60, title="Plan the week")
    broken = await _block(db, sample_user, _at(18, 9), 60, title="Write report")
    dropped = await _block(db, sample_user, _at(18, 11), 60, title="Read", status="cancelled")
    await _use_site(db, sample_user, device, "reddit.com", _at(18, 9, 12), 5)
    await _use_app(db, sample_user, device, "com.google.android.youtube", _at(18, 9, 30), 15)
    await _use_site(db, sample_user, device, "news.com", _at(18, 13), 7)
    db.add(
        SessionFeedback(
            user_id=sample_user.id,
            time_block_id=broken.id,
            focus_rating=2,
            work_rating=3,
            note="Kept drifting to video",
        )
    )
    await db.flush()

    today = (await _day(db, sample_user, date(2026, 6, 18))).detail

    assert today.date == date(2026, 6, 18)
    assert [block.title for block in today.blocks] == ["Plan the week", "Write report", "Read"]
    by_id = {block.id: block for block in today.blocks}
    row = by_id[broken.id]
    assert (row.start_time, row.end_time) == ("09:00", "10:00")
    assert (row.planned_minutes, row.focused_minutes, row.opens) == (60, 40, 2)
    assert row.breaker_app == "YouTube"
    assert row.first_slip_minute == 12
    assert row.check_in is not None
    assert (row.check_in.focus_rating, row.check_in.work_rating) == (2, 3)
    assert row.check_in.note == "Kept drifting to video"
    quiet = by_id[clean.id]
    assert quiet.breaker_app is None and quiet.first_slip_minute is None
    assert quiet.check_in is None and quiet.focused_minutes == 60
    assert by_id[dropped.id].status == "cancelled"
    marks = sorted(today.marks, key=lambda mark: mark.minute)
    assert [(m.minute, m.label, m.in_focus) for m in marks] == [
        (9 * 60 + 12, "reddit.com", True),
        (9 * 60 + 30, "YouTube", True),
        (13 * 60, "news.com", False),
    ]
    assert (today.ribbon_start_hour, today.ribbon_end_hour) == (7, 23)


async def test_a_running_session_is_a_focus_block_until_now(db, sample_user):
    device = await _device(db, sample_user)
    block = TimeBlock(
        user_id=sample_user.id,
        title="Focus session",
        block_type="focus",
        source="manual",
        starts_at=_at(18, 11),
        ends_at=None,
        status="in_progress",
    )
    db.add(block)
    await db.flush()
    await _use_site(db, sample_user, device, "reddit.com", _at(18, 11, 20), 10)

    today = (await _day(db, sample_user, date(2026, 6, 18))).detail

    row = today.blocks[0]
    assert (row.status, row.planned_minutes, row.focused_minutes) == ("in_progress", 60, 50)
    assert row.opens == 1 and row.breaker_app == "reddit.com"


# --- AC14: the target offer ------------------------------------------------------------


async def _weekdays_hit(db, user, hit: int, *, minutes: int = 120) -> None:
    """Mon 15 .. Fri 19 June: the first ``hit`` days reach ``minutes``, the rest a 30 minute block."""
    for offset in range(5):
        await _block(db, user, _at(15 + offset, 9), minutes if offset < hit else 30)


async def test_offers_a_raise_after_four_hits_of_five_weekdays(db, sample_user):
    rule = await _rule(db, sample_user, "Focus for 2 hours a day")
    await _weekdays_hit(db, sample_user, 4)

    response = await _week(db, sample_user, date(2026, 6, 22), now=MONDAY_NEXT)

    offer = response.target.offer
    assert offer is not None
    assert (offer.direction, offer.from_minutes, offer.to_minutes) == ("raise", 120, 135)
    assert (offer.count, offer.of_days) == (4, 5)
    assert offer.statement == "You hit 2h on 4 of the last 5 weekdays."
    assert (response.target.rule_id, response.target.minutes) == (rule.id, 120)
    # Reading the page never edits the rule.
    await db.refresh(rule)
    assert rule.text == "Focus for 2 hours a day"


async def test_offers_a_step_down_after_four_misses_of_five_weekdays(db, sample_user):
    await _rule(db, sample_user, "4h of deep work daily")
    await _weekdays_hit(db, sample_user, 1, minutes=240)

    offer = (await _week(db, sample_user, date(2026, 6, 22), now=MONDAY_NEXT)).target.offer

    assert offer is not None
    assert (offer.direction, offer.from_minutes, offer.to_minutes) == ("step_down", 240, 225)
    assert offer.count == 4
    assert offer.statement == "You missed 4h on 4 of the last 5 weekdays."


@pytest.mark.parametrize("hits", [2, 3])
async def test_no_offer_between_the_thresholds(db, sample_user, hits):
    await _rule(db, sample_user, "Focus for 2 hours a day")
    await _weekdays_hit(db, sample_user, hits)

    response = await _week(db, sample_user, date(2026, 6, 22), now=MONDAY_NEXT)

    assert response.target.offer is None
    assert response.target.minutes == 120


async def test_no_offer_without_a_rule_and_the_weekend_does_not_count(db, sample_user):
    await _weekdays_hit(db, sample_user, 5)
    assert (await _week(db, sample_user, date(2026, 6, 22), now=MONDAY_NEXT)).target.offer is None

    await _rule(db, sample_user, "Focus for 2 hours a day")
    # Saturday and Sunday misses are not weekdays: four hits of five still raises.
    await _weekdays_hit(db, sample_user, 4)
    response = await _week(db, sample_user, date(2026, 6, 22), now=MONDAY_NEXT)
    assert response.target.offer is not None


async def test_accept_edits_the_rule_memory_and_only_then(db, sample_user):
    rule = await _rule(db, sample_user, "Focus for 2 hours a day")
    await _weekdays_hit(db, sample_user, 4)

    result = await focus_week.accept_target(
        db,
        sample_user.id,
        FocusTargetAcceptRequest(direction="raise", to_minutes=135),
        now=MONDAY_NEXT,
    )

    assert (result.rule_id, result.minutes) == (rule.id, 135)
    assert result.rule_text == "Focus for 135 minutes a day"
    await db.refresh(rule)
    assert rule.text == "Focus for 135 minutes a day"
    memories = (await db.execute(select(Memory).where(Memory.user_id == sample_user.id))).all()
    assert len(memories) == 1  # edited in place, no new rule


async def test_an_accepted_raise_is_not_followed_by_a_step_down(db, sample_user):
    """Days that met the old target are not judged against the new one."""
    rule = await _rule(db, sample_user, "Focus for 2 hours a day")
    await _weekdays_hit(db, sample_user, 4)
    await focus_week.accept_target(
        db,
        sample_user.id,
        FocusTargetAcceptRequest(direction="raise", to_minutes=135),
        now=MONDAY_NEXT,
    )
    rule.updated_at = MONDAY_NEXT.replace(tzinfo=None)  # the edit happened that Monday
    await db.flush()

    tuesday = MONDAY_NEXT + timedelta(days=1)
    response = await _week(db, sample_user, date(2026, 6, 22), now=tuesday)

    assert response.target.minutes == 135
    assert response.target.offer is None


async def test_accept_keeps_the_owners_hours_style(db, sample_user):
    rule = await _rule(db, sample_user, "Deep work 2h daily")
    await _weekdays_hit(db, sample_user, 4, minutes=120)
    # 120 -> 135 is not a whole hour, so it is written in minutes.
    await focus_week.accept_target(
        db,
        sample_user.id,
        FocusTargetAcceptRequest(direction="raise", to_minutes=135),
        now=MONDAY_NEXT,
    )
    await db.refresh(rule)
    assert rule.text == "Deep work 135m daily"


async def test_accept_refuses_what_is_not_on_offer(db, sample_user):
    rule = await _rule(db, sample_user, "Focus for 2 hours a day")
    await _weekdays_hit(db, sample_user, 4)

    for request in (
        FocusTargetAcceptRequest(direction="raise", to_minutes=150),
        FocusTargetAcceptRequest(direction="step_down", to_minutes=105),
    ):
        with pytest.raises(ValueError):
            await focus_week.accept_target(db, sample_user.id, request, now=MONDAY_NEXT)
    await db.refresh(rule)
    assert rule.text == "Focus for 2 hours a day"


async def test_accept_route_edits_the_rule_when_offered_and_conflicts_otherwise(
    client, db, sample_user
):
    headers = {"Authorization": f"Bearer {create_token(sample_user.id)}"}
    rule = await _rule(db, sample_user, "Focus for 2 hours a day")
    # With no focus history the last five weekdays are all misses: a step-down is on offer.
    week = await client.get("/api/mental/focus-week", headers=headers)
    offer = week.json()["target"]["offer"]
    assert offer["direction"] == "step_down" and offer["to_minutes"] == 105

    wrong = await client.post(
        "/api/mental/target/accept", headers=headers, json={"direction": "raise", "to_minutes": 135}
    )
    assert wrong.status_code == 409
    await db.refresh(rule)
    assert rule.text == "Focus for 2 hours a day"

    accepted = await client.post(
        "/api/mental/target/accept",
        headers=headers,
        json={"direction": "step_down", "to_minutes": 105},
    )
    assert accepted.status_code == 200
    assert accepted.json() == {
        "rule_id": rule.id,
        "rule_text": "Focus for 105 minutes a day",
        "minutes": 105,
    }


# --- AC17: lessons -----------------------------------------------------------------------


async def test_lists_planning_lessons_about_focus(db, sample_user):
    block = await _block(db, sample_user, _at(16, 9))
    feedback = SessionFeedback(user_id=sample_user.id, time_block_id=block.id, focus_rating=4)
    meeting = await _block(db, sample_user, _at(16, 14), block_type="meeting")
    meeting_feedback = SessionFeedback(user_id=sample_user.id, time_block_id=meeting.id)
    db.add_all([feedback, meeting_feedback])
    await db.flush()
    mentions = await _rule(
        db,
        sample_user,
        "Focus holds when I start with the smallest step",
        kind="lesson",
        source_quote="started small and it worked",
    )
    from_check_in = await _rule(
        db,
        sample_user,
        "Phone in the other room",
        kind="lesson",
        source_ref_type="session_feedback",
        source_ref_id=feedback.id,
    )
    await _rule(db, sample_user, "Meetings run long on Fridays", kind="lesson")
    await _rule(
        db,
        sample_user,
        "Short notes",
        kind="lesson",
        source_ref_type="session_feedback",
        source_ref_id=meeting_feedback.id,
    )
    await _rule(db, sample_user, "Focus on protein", kind="lesson", domain="health")
    await _rule(db, sample_user, "Focus for 2 hours a day", kind="rule")
    await _rule(db, sample_user, "Focus is a gift", kind="lesson", status="forgotten")

    lessons = (await _week(db, sample_user, date(2026, 6, 15))).lessons

    assert {lesson.id for lesson in lessons} == {mentions.id, from_check_in.id}
    by_id = {lesson.id: lesson for lesson in lessons}
    assert by_id[mentions.id].quote == "started small and it worked"
    assert by_id[from_check_in.id].saved_from == "Focus check-in"
    assert by_id[from_check_in.id].saved_at is not None


# --- robustness and cost ---------------------------------------------------------------------


async def test_a_pause_whose_block_was_deleted_never_breaks_the_page(db, sample_user):
    device = await _device(db, sample_user)
    db.add(
        FocusPause(
            user_id=sample_user.id,
            device_id=device.id,
            occurred_at=_at(16, 9, 5).replace(tzinfo=None),
            platform="web",
            domain="reddit.com",
            time_block_id="deleted-block-id",
            outcome="answered",
            answer="bored",
        )
    )
    await db.flush()

    response = await _week(db, sample_user, date(2026, 6, 15))

    assert response.why.pauses.total >= 0
    assert response.figures.in_focus_opens.value == 0


async def test_an_empty_period_is_all_zeros_not_an_error(db, sample_user):
    response = await _week(db, sample_user, date(2026, 1, 5), "month", now=_at(5, 9, month=7))

    assert response.figures.focused_minutes.value == 0
    assert response.figures.follow_through.done == 0
    assert response.in_focus_apps == [] and response.outside_apps == []
    assert response.lessons == []
    assert len(response.days) == 31


async def test_a_month_reads_as_many_queries_as_a_week(db, sample_user):
    device = await _device(db, sample_user)
    for day in range(1, 29):
        await _block(db, sample_user, _at(day, 9), 60)
        await _use_site(db, sample_user, device, "reddit.com", _at(day, 9, 5), 5)
    await _rule(db, sample_user, "Focus for 2 hours a day")
    statements: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    engine = db.bind.sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        await _week(db, sample_user, date(2026, 6, 15), "week", now=_at(28, 12))
        week_queries = len(statements)
        statements.clear()
        month = await _week(db, sample_user, date(2026, 6, 15), "month", now=_at(28, 12))
        month_queries = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", count)

    assert month_queries == week_queries
    assert month_queries <= 10
    assert month.figures.in_focus_opens.value == 28


async def test_planned_minutes_include_blocks_later_in_the_week(db, sample_user):
    """A block not yet begun is on the plan; it adds no focused minutes until it starts."""
    await _block(db, sample_user, _at(18, 9), 60)  # Thursday morning, done
    await _block(db, sample_user, _at(18, 15), 90, status="planned")  # Thursday afternoon
    await _block(db, sample_user, _at(19, 9), 120, status="planned")  # Friday
    await _block(db, sample_user, _at(19, 14), 60, status="cancelled")  # dropped

    response = await _week(db, sample_user, date(2026, 6, 15), now=THURSDAY_NOON)

    by_day = {day.day: day for day in response.days}
    assert (by_day[date(2026, 6, 18)].planned_min, by_day[date(2026, 6, 18)].focused_min) == (
        150,
        60,
    )
    assert (by_day[date(2026, 6, 19)].planned_min, by_day[date(2026, 6, 19)].focused_min) == (
        120,
        0,
    )


async def test_a_site_marked_as_work_is_never_distraction(db, sample_user):
    """Work during focus is focus; the same site after the block is neutral time."""
    device = await _device(db, sample_user)
    db.add(
        WellbeingTrackedDomain(
            user_id=sample_user.id, kind="web", domain="docs.google.com", category="professional"
        )
    )
    await _block(db, sample_user, _at(16, 9), 60)
    # 20 minutes from 09:50: ten inside the block, ten after it ends.
    await _use_site(db, sample_user, device, "docs.google.com", _at(16, 9, 50), 20)
    await _use_site(db, sample_user, device, "reddit.com", _at(16, 9, 10), 5)

    response = await _week(db, sample_user, date(2026, 6, 15))

    day = {d.day: d for d in response.days}[date(2026, 6, 16)]
    assert (day.in_focus_opens, day.in_focus_minutes) == (1, 5)  # reddit only
    assert day.focused_min == 55
    assert day.outside_opens == 0  # the work open happened inside the block
    assert day.outside_minutes == 10
    assert [row.label for row in response.in_focus_apps] == ["reddit.com"]


async def test_the_day_read_works_for_a_past_day_with_figures_and_pauses(db, sample_user):
    device = await _device(db, sample_user)
    await _rule(db, sample_user, "Focus for 2 hours a day")
    await _block(db, sample_user, _at(16, 9), 90, title="Write")
    await _block(db, sample_user, _at(16, 14), 30, title="Plan", status="cancelled")
    await _use_site(db, sample_user, device, "reddit.com", _at(16, 9, 30), 10)
    await _use_site(db, sample_user, device, "news.com", _at(16, 18), 20)
    for minute, outcome, answer in ((31, "answered", "needed a break"), (40, "back", None)):
        db.add(
            FocusPause(
                user_id=sample_user.id,
                device_id=device.id,
                occurred_at=_at(16, 9, minute).replace(tzinfo=None),
                platform="web",
                domain="reddit.com",
                outcome=outcome,
                answer=answer,
            )
        )
    await db.flush()

    day = await _day(db, sample_user, date(2026, 6, 16))

    assert day.date == date(2026, 6, 16) and day.today == date(2026, 6, 18)
    assert (day.focused_minutes, day.block_count, day.in_focus_opens) == (80, 1, 1)
    assert day.target_minutes == 120
    assert day.outside_minutes == 20
    assert [b.status for b in day.detail.blocks] == ["done", "cancelled"]
    assert [(p.time, p.label, p.outcome, p.answer) for p in day.pauses] == [
        ("09:31", "reddit.com", "answered", "needed a break"),
        ("09:40", "reddit.com", "back", None),
    ]
    assert (day.pause_counts.total, day.pause_counts.answered) == (2, 1)


async def test_a_past_day_with_no_focus_is_empty_not_an_error(db, sample_user):
    day = await _day(db, sample_user, date(2026, 6, 10))

    assert day.focused_minutes == 0 and day.block_count == 0
    assert day.detail.blocks == [] and day.pauses == []


async def test_the_focus_day_route_returns_the_day(client, db, sample_user):
    await _block(db, sample_user, _at(16, 9), 60)
    await db.commit()
    headers = {"Authorization": f"Bearer {create_token(sample_user.id)}"}

    res = await client.get("/api/mental/focus-day?date=2026-06-16", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json()["focused_minutes"] == 60
    week = await client.get("/api/mental/focus-week?start=2026-06-15", headers=headers)
    assert "best_hours" not in week.json() and "today_detail" not in week.json()
