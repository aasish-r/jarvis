"""Persistence for the weekly review and the behaviour contract (#188).

Kept out of ``coaching/models.py`` deliberately: the review is a *draft* — one
row per user and completed week, resumed across visits — while the commitment
table next door is the durable promise. The draft stores what the user has
answered so far, never a score: ``numbers`` is a set of counts, ``pattern`` is
one observation with its sample size, ``change`` is one sentence, and
``behaviour`` is the WOOP contract that step four sets.

``CoachBehaviourContract`` is the missing piece the design record names in §5.5:
a behaviour is an ordinary ``SlotSeries`` (no second behaviour object), and the
contract adds the three things the series cannot carry — the anchor, the bad-day
minimum and the if–then. It is keyed by ``(user, week, behaviour)`` so one review
week cannot quietly acquire two behaviours.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    JSON,
    Date,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import OwnedBase, TimestampMixin

#: Steps are 1 numbers, 2 pattern, 3 change, 4 behaviour; 5 means complete.
REVIEW_FIRST_STEP = 1
REVIEW_LAST_STEP = 4
REVIEW_COMPLETE_STEP = 5


class CoachWeeklyReview(OwnedBase, TimestampMixin):
    """One resumable weekly-review draft per user and completed week.

    ``step`` is the only progress marker, so an answered step is persisted by
    moving it forward. ``numbers`` and ``pattern`` are computed once when the
    draft is created (the reviewed week is over, so they cannot drift), while
    ``change`` and ``behaviour`` are the user's own answers. ``commitment_id``
    is the single promise step four creates; keeping it here is what makes a
    re-answer idempotent.
    """

    __tablename__ = "coach_weekly_reviews"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "week_start",
            name="uq_coach_weekly_reviews_user_week",
        ),
        Index("ix_coach_weekly_reviews_user_week", "user_id", "week_start"),
    )

    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    step: Mapped[int] = mapped_column(
        Integer, nullable=False, default=REVIEW_FIRST_STEP, server_default="1"
    )
    numbers: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    pattern: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # ``change`` is a SQL-ish word; the column keeps the explicit suffix while
    # the attribute matches the wire field.
    change: Mapped[str | None] = mapped_column("change_text", Text, nullable=True)
    behaviour: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    commitment_id: Mapped[str | None] = mapped_column(
        ForeignKey("coaching_commitments.id", ondelete="SET NULL"), nullable=True
    )


class CoachBehaviourContract(OwnedBase, TimestampMixin):
    """The invented part of a behaviour: anchor, bad-day minimum, if–then.

    The behaviour itself is an ordinary ``SlotSeries`` (``series_id``); this row
    only records what a recurrence rule cannot express. ``week_start`` is the
    reviewed week — the series materializes the following week — so a review
    week can be read back as "the behaviour I set" without guessing.
    """

    __tablename__ = "coach_behaviour_contracts"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "week_start",
            "behaviour",
            name="uq_coach_behaviour_contracts_user_week_behaviour",
        ),
        Index("ix_coach_behaviour_contracts_user_week", "user_id", "week_start"),
    )

    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    behaviour: Mapped[str] = mapped_column(Text, nullable=False)
    anchor: Mapped[str] = mapped_column(Text, nullable=False)
    bad_day_minimum: Mapped[str] = mapped_column(Text, nullable=False)
    if_then: Mapped[str] = mapped_column(Text, nullable=False)
    series_id: Mapped[str | None] = mapped_column(
        ForeignKey("slot_series.id", ondelete="SET NULL"), nullable=True
    )
    commitment_id: Mapped[str | None] = mapped_column(
        ForeignKey("coaching_commitments.id", ondelete="SET NULL"), nullable=True
    )


__all__ = [
    "REVIEW_COMPLETE_STEP",
    "REVIEW_FIRST_STEP",
    "REVIEW_LAST_STEP",
    "CoachBehaviourContract",
    "CoachWeeklyReview",
]
