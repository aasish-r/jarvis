from datetime import date, datetime, time
from typing import Literal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    event,
    func,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.core.models import OwnedBase, TimestampMixin

LifeArea = Literal["work", "personal"]

#: The one meaning of "closed": a task that has left the open plan. A task is
#: *open* exactly when its status is not in this tuple (so a skipped task is not
#: open). Every open/closed filter, board zone and coaching read imports this.
CLOSED_STATUSES = ("done", "skipped")


def is_open_status(status: str | None) -> bool:
    """True when ``status`` is still part of the open plan."""
    return status not in CLOSED_STATUSES


class TaskSeries(OwnedBase, TimestampMixin):
    """The internal anchor of a repeating task (never a user-visible noun).

    It stores the repeat rule plus the template fields every occurrence copies.
    It has no status lifecycle: each scheduled day gets its own ordinary ``Task``
    row linked through ``Task.series_id``. ``ended_at`` is the stop signal and
    ``materialized_through`` the last date considered by the materializer.
    """

    __tablename__ = "task_series"
    __table_args__ = (Index("ix_task_series_user_start", "user_id", "start_date"),)

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3, server_default="3")
    life_area: Mapped[LifeArea] = mapped_column(
        String(20), nullable=False, default="personal", server_default="personal"
    )
    goal_id: Mapped[str | None] = mapped_column(
        ForeignKey("goals.id", ondelete="SET NULL"), nullable=True
    )
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    effort_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    effort_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    scheduled_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    source: Mapped[str] = mapped_column(
        String(50), nullable=False, default="manual", server_default="manual"
    )

    #: How the schedule is expressed: ``date_set`` (a rule that names dates) or
    #: ``quota`` ("N times a week, any day" — no date is ever derived). A quota is
    #: a cadence on this anchor, never a second object (#272).
    cadence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="date_set", server_default="date_set"
    )
    #: The quota's period: ``week`` (Monday-anchored, the commitment read's week)
    #: or ``month`` (the user-local calendar month). NULL for a date-set series.
    period: Mapped[str | None] = mapped_column(String(10), nullable=True)
    #: The quota's target count per period; NULL for a date-set series.
    target_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # The rule, in the Planner's stored vocabulary (``MTWTFSS`` mask, Mon-first).
    freq: Mapped[str] = mapped_column(String(20), nullable=False)
    interval: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    dow_mask: Mapped[str | None] = mapped_column(String(7), nullable=True)
    month_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    until: Mapped[date | None] = mapped_column(Date, nullable=True)
    count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: First rule date on/after the creation day: the interval grid steps from here.
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    #: "Stop repeating": no occurrence is created after this write.
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    #: Watermark: the last date whose occurrences were considered.
    materialized_through: Mapped[date | None] = mapped_column(Date, nullable=True)


class Task(OwnedBase, TimestampMixin):
    __tablename__ = "tasks"
    __table_args__ = (
        UniqueConstraint("user_id", "reference_number"),
        # One occurrence per series per scheduled day. Deliberately a plain
        # unique index, NOT filtered by ``deleted_at``: a soft-deleted (or not
        # yet purged) occurrence keeps occupying its slot, so the materializer
        # can never silently re-create a day the user removed. One-off rows
        # (``series_id`` NULL) are unaffected because SQL treats NULLs as
        # distinct in a unique index.
        Index("uq_tasks_series_scheduled_date", "series_id", "scheduled_date", unique=True),
    )

    reference_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    goal_id: Mapped[str | None] = mapped_column(ForeignKey("goals.id"), nullable=True)
    life_area: Mapped[LifeArea] = mapped_column(
        String(20), nullable=False, default="personal", server_default="personal"
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ai_reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    effort_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    effort_category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    scheduled_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    deferred_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sort_rank: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", index=True)

    # Board-only state (whiteboard, #219). ``board_rank`` is the per-user manual
    # order interpreted at render (NULL = never placed, sorts after ranked
    # cards); ``note_color`` is the optional four-swatch tint (NULL = automatic);
    # ``added_by`` is provenance for the Assistant marker (NULL = unknown).
    board_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note_color: Mapped[str | None] = mapped_column(String(20), nullable=True)
    added_by: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Recurring-task linkage (T2 #240). NULL = one-off task. The internal anchor
    # is loaded eagerly so a read can echo the rule without an implicit async
    # lazy load; the property readers below never trigger IO.
    series_id: Mapped[str | None] = mapped_column(
        ForeignKey("task_series.id", ondelete="SET NULL"), nullable=True, index=True
    )
    series: Mapped[TaskSeries | None] = relationship("TaskSeries", lazy="selectin")
    #: Set only when the system closes a missed occurrence; NULL means a user
    #: skip or a normal task. "missed" is derived from this, never a status.
    auto_skipped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    #: A quota completion's target snapshot: the target in force the day it was
    #: logged, so a later target change cannot rewrite a past week's denominator.
    #: NULL for every date-set occurrence and every one-off task.
    quota_target: Mapped[int | None] = mapped_column(Integer, nullable=True)
    #: How many completions one quota log row records. There is still one row per
    #: local day ("twice today" is one row with ``quota_count = 2``), and every
    #: counting read sums this instead of counting rows. NULL on every other task
    #: (and on pre-count quota rows), read as 1.
    quota_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Populated dynamically by service.py for response serialization. Not a column.
    comment_count: int = 0  # type: ignore[assignment]

    @property
    def count(self) -> int | None:
        """The wire's ``count``: completions this quota row records, else None.

        The column is ``quota_count`` so it reads beside ``quota_target``; the
        add-only API field is the plain word ``count`` the log route accepts.
        """
        return self.quota_count

    @property
    def repeat(self) -> dict | None:
        """The series rule echoed on a read, or None for one-off/stopped rows."""
        from app.domains.tasks.recurrence import repeat_payload

        return repeat_payload(self.__dict__.get("series"))

    @property
    def repeat_label(self) -> str | None:
        """The human cadence label for the row's series, or None."""
        from app.domains.tasks.recurrence import repeat_label

        return repeat_label(self.__dict__.get("series"))

    @property
    def missed(self) -> bool:
        """True only for a system-closed (auto-skipped) occurrence."""
        return self.auto_skipped_at is not None


@event.listens_for(Session, "before_flush")
def assign_task_reference_numbers(session: Session, _flush_context, _instances) -> None:
    new_tasks = [
        task for task in session.new if isinstance(task, Task) and task.reference_number is None
    ]
    for user_id in {task.user_id for task in new_tasks}:
        next_reference = session.execute(
            select(func.max(Task.reference_number)).where(Task.user_id == user_id)
        ).scalar_one_or_none()
        for task in (task for task in new_tasks if task.user_id == user_id):
            next_reference = 1000 if next_reference is None else next_reference + 1
            task.reference_number = next_reference
