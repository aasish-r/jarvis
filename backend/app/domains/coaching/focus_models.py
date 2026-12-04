"""Coaching's focus contracts (#557): this week's change, the next pattern, the lesson offer.

Shapes only (T1); T6 implements the reads in ``coaching/focus.py`` behind them.
Coaching reads mental, never the other way round: mental stores no coaching state
and never imports this module.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.domains.coaching.reasons import Reason

#: Where a pattern came from: block timing, the app that broke blocks, a pause theme,
#: a dropped-item reason, or a non-focus planning pattern.
PatternKind = Literal["timing", "breaker_app", "pause_theme", "reason", "planning"]

#: The measure a pattern (and the change made from it) is judged by.
#: ``clean_blocks``: focus blocks with no in-block opens, of all blocks in the slot.
#: ``app_breaks``: blocks the app broke, of blocks it could have.
#: ``theme_answers``: pause answers in the theme, of all answers.
#: ``in_focus_distraction``: in-focus opens and minutes (the default for a typed change).
#: ``done_rate``: done of planned items (the existing planning patterns).
PatternMeasure = Literal[
    "clean_blocks", "app_breaks", "theme_answers", "in_focus_distraction", "done_rate"
]


class PatternSource(BaseModel):
    """The kind and measure behind a pattern, so a change can be checked later."""

    kind: PatternKind
    measure: PatternMeasure
    #: What the measure is narrowed to, in words: "afternoon", "Instagram",
    #: a theme label. ``None`` for the whole of focus.
    subject: str | None = None


class FocusCount(BaseModel):
    """One side of a before-vs-since comparison, as counts (never a score)."""

    #: The count: clean blocks, broken blocks, theme answers or in-focus opens.
    count: int = 0
    #: The denominator where the measure has one ("1 of 6"); ``None`` otherwise.
    of: int | None = None
    #: In-focus distraction minutes, for the ``in_focus_distraction`` measure.
    minutes: int | None = None
    #: Days the side covers.
    days: int = 0


class FocusChangeContract(BaseModel):
    """This week's change as set in the Weekly review."""

    behaviour: str
    anchor: str
    if_then: str
    bad_day_minimum: str


class FocusChangeOut(BaseModel):
    """``GET /api/coaching/focus/change``: the change card at the top of the page (AC4)."""

    #: The Monday of the week the change belongs to.
    week_start: date
    #: ``None`` when no change was set this week (the page shows a quiet empty state).
    change: FocusChangeContract | None = None
    #: The day "since" starts: the first day of the change's week.
    started_on: date | None = None
    #: The measure compared; from the pattern the change came from, or the default.
    source: PatternSource | None = None
    before: FocusCount | None = None
    since: FocusCount | None = None
    #: One line, e.g. "afternoon blocks clean: 1 of 6 before, 2 of 3 since".
    statement: str | None = None


class FocusPatternOut(BaseModel):
    """One focus Coaching Signal with its proposed change (AC13)."""

    #: Stable signal id; accept carries it into the Weekly review.
    id: str
    #: Stated with its sample size, e.g. "Instagram broke 4 of your last 6 afternoon blocks".
    statement: str
    sample_size: int
    #: The one change it proposes, in Weekly review terms.
    proposed_change: str
    source: PatternSource
    #: Optional coaching ``Reason`` the pattern matches (the closed taxonomy, #178).
    reason: Reason | None = None


class FocusNextOut(BaseModel):
    """``GET /api/coaching/focus/next``: one pattern, or none before ~2 weeks of history."""

    pattern: FocusPatternOut | None = None


class FocusNextAcceptIn(BaseModel):
    """``POST /api/coaching/focus/next/accept``: carry a pattern into the coming review.

    Name the pattern from ``/focus/next`` by ``pattern_id``, or a "why" theme by its
    label in ``theme`` ("Make this next week's change" on a theme idea).
    """

    pattern_id: str | None = None
    theme: str | None = Field(default=None, max_length=120)


class FocusNextAcceptOut(BaseModel):
    """The Weekly review the pattern was carried into and the pattern itself."""

    #: The Monday of the review week whose step 2 will show it (step 3 pre-filled).
    week_start: date
    pattern: FocusPatternOut


class LessonOfferOut(BaseModel):
    """On a review that closes a week whose change held: "Keep it as a lesson" (AC17)."""

    #: The lesson text to save as a Memory lesson under Planning.
    text: str
    #: The evidence quote saved with it ("afternoon blocks clean: 1 of 6 before, 4 of 5 since").
    quote: str
