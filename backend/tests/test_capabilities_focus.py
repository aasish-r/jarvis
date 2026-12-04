"""``focus.week`` answers "how was my focus this week?" from the Focus page's read (#557 T10)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from functools import partial

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities import focus as focus_capability
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.domains.mental import focus_week
from app.domains.mental.models import FocusPause
from app.domains.planner.models import TimeBlock
from app.domains.wellbeing.models import WellbeingDevice, WellbeingEvent

THURSDAY_NOON = datetime(2026, 6, 18, 12, 0, tzinfo=UTC)
TODAY = date(2026, 6, 18)


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 6, day, hour, minute, tzinfo=UTC)


@pytest.fixture(autouse=True)
async def _owner_and_clock(db, sample_user, monkeypatch):
    sample_user.timezone = "UTC"
    await db.flush()
    # The capability reads the real clock; pin the page's read to the test's Thursday.
    monkeypatch.setattr(
        focus_capability,
        "get_focus_week",
        partial(focus_week.get_focus_week, now=THURSDAY_NOON),
    )


async def _run(db, user, payload: dict | None = None):
    capability = build_default_registry().get("focus.week")
    assert capability is not None
    params = capability.input_schema.model_validate(payload or {})
    context = CapabilityContext(db=db, user_id=user.id, today=TODAY)
    return await capability.run(context, params)


async def _focus_morning(db, user, day: int) -> None:
    db.add(
        TimeBlock(
            user_id=user.id,
            title="Deep work",
            block_type="focus",
            source="manual",
            starts_at=_at(day, 9),
            ends_at=_at(day, 10),
            status="done",
        )
    )
    await db.flush()


async def _reddit_in_focus(db, user, day: int) -> WellbeingDevice:
    device = WellbeingDevice(user_id=user.id, name="Chrome", token_hash="x")
    db.add(device)
    await db.flush()
    for kind, at in (("tab_focused", _at(day, 9, 5)), ("tab_blurred", _at(day, 9, 20))):
        db.add(
            WellbeingEvent(
                user_id=user.id,
                device_id=device.id,
                event_type=kind,
                domain="reddit.com",
                platform="web",
                occurred_at=at,
            )
        )
    await db.flush()
    return device


def test_focus_week_is_a_visible_read_with_no_view():
    capability = build_default_registry().get("focus.week")
    assert capability is not None
    assert capability.permission_scope is PermissionScope.read
    assert not capability.hidden and not capability.core


async def test_answers_with_time_distraction_top_app_and_top_theme(db, sample_user):
    await _focus_morning(db, sample_user, 16)
    device = await _reddit_in_focus(db, sample_user, 16)
    for index in range(10):
        db.add(
            FocusPause(
                user_id=sample_user.id,
                device_id=device.id,
                occurred_at=_at(16, 9, 6).replace(tzinfo=None) + timedelta(seconds=index),
                platform="web",
                domain="reddit.com",
                outcome="answered",
                answer="bored while stuck",
                theme="Bored when stuck",
            )
        )
    await db.flush()

    result = await _run(db, sample_user)

    text = result.output["text"]
    assert "Focused 45m" in text
    assert "top app reddit.com" in text
    assert '"Bored when stuck"' in text
    assert result.views == []
    # The same read the page draws.
    page = await focus_week.get_focus_week(db, sample_user.id, TODAY, "week", now=THURSDAY_NOON)
    assert page.figures.focused_minutes.value == 45
    assert page.in_focus_apps[0].label == "reddit.com"
    assert page.why.themes[0].label == "Bored when stuck"


async def test_last_week_reads_the_previous_week(db, sample_user):
    await _focus_morning(db, sample_user, 10)

    result = await _run(db, sample_user, {"when": "last"})

    assert result.output["start"] == "2026-06-08"
    assert result.output["end"] == "2026-06-14"
    assert "Focused 1h" in result.output["text"]


async def test_a_month_reads_the_calendar_month(db, sample_user):
    result = await _run(db, sample_user, {"period": "month"})

    assert (result.output["start"], result.output["end"]) == ("2026-06-01", "2026-06-30")


async def test_an_empty_week_says_so_plainly(db, sample_user):
    result = await _run(db, sample_user)

    text = result.output["text"]
    assert "Focused 0m" in text
    assert "No tracked-app use during focus blocks." in text


async def test_the_change_and_next_pattern_read_as_clean_sentences(db, sample_user, monkeypatch):
    """The owner's change often ends with a full stop: the prose never doubles it."""
    from app.domains.coaching import focus as coaching_focus
    from app.domains.coaching.focus_models import (
        FocusChangeContract,
        FocusChangeOut,
        FocusNextOut,
        FocusPatternOut,
        PatternSource,
    )

    async def change(*_args, **_kwargs):
        return FocusChangeOut(
            week_start=date(2026, 6, 15),
            change=FocusChangeContract(
                behaviour="Phone in a drawer before each block.",
                anchor="At my desk",
                if_then="If I reach for it, I put it back",
                bad_day_minimum="Ten minutes",
            ),
            statement="afternoon blocks clean: 1 of 6 before, 3 of 4 since.",
        )

    async def next_pattern(*_args, **_kwargs):
        return FocusNextOut(
            pattern=FocusPatternOut(
                id="focus_breaker_app:focus_app:Instagram",
                statement="Instagram broke 4 of your last 6 focus blocks.",
                sample_size=6,
                source=PatternSource(kind="breaker_app", measure="app_breaks", subject="Instagram"),
                proposed_change="Put Instagram out of reach before each block.",
            )
        )

    monkeypatch.setattr(coaching_focus, "focus_change", change)
    monkeypatch.setattr(coaching_focus, "focus_next", next_pattern)

    text = (await _run(db, sample_user)).output["text"]

    assert (
        "This week's change: Phone in a drawer before each block. "
        "afternoon blocks clean: 1 of 6 before, 3 of 4 since." in text
    )
    assert (
        "Next to try: Put Instagram out of reach before each block "
        "(Instagram broke 4 of your last 6 focus blocks)." in text
    )
    assert ".." not in text
