"""Fold Guidelines and Learnings into Memory, then drop them (#552, ADR-0060)

A fixed mapping, no model involved:

* every **active guideline** becomes a ``rule`` memory under ``planning``: its text,
  its weekdays from ``dow_mask`` (``MTWTFSS`` with ``-`` for an off day; Monday is
  0), no time. ``is_hard`` is dropped. A guideline on every day carries no
  schedule (a rule with no weekdays applies every day);
* every **active learning** becomes a ``lesson`` memory under ``planning`` with the
  text "title: lesson", or the lesson alone when that exceeds 500 characters (the
  lesson itself is cut to 500 if it is longer still). Evidence is dropped.

Every copy keeps its provenance in ``source_ref`` (``guideline`` / ``learning`` and
the old id) and is ``user_stated``: both stores held the owner's own words. Two
learnings keep a better link instead: one saved from block feedback points at that
feedback (``session_feedback``, its note as the quote), so editing the note later
rewrites this lesson; one approved from the journal is ``journal_extracted`` and
points at its entry (``input_source``), as new journal lessons do.

A guideline switched off on every day (``-------``) is kept but never loads: it
goes to ``looked_up``. A guideline written before guidelines were text-first
(kinds ``time_budget`` / ``rule`` with structured params) is worded from its
params. A copy whose text matches an active memory of the same owner (or an
earlier copy) is skipped, so the fold makes no duplicates.

Pending ``learning`` / ``learning_evidence`` suggestions can no longer be approved,
so they are dismissed with ``parsed_data.resolved_by = "system"`` (as #550 did for
mood). Then ``session_feedback.learning_id``, ``learning_evidence``, ``learnings``
and ``guidelines`` are dropped.

The downgrade recreates the empty tables and the column. The copied memories stay
(they are indistinguishable from ones the owner saved) and the dismissed
suggestions stay dismissed.

Revision ID: 2026_12_01_fold_guidelines_learnings
Revises: 2026_12_01_scoped_memory
"""

import json
import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

logger = logging.getLogger("alembic.runtime.migration")

revision: str = "2026_12_01_fold_guidelines_learnings"
down_revision: str | Sequence[str] | None = "2026_12_01_scoped_memory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MEMORY_TEXT_MAX = 500
RETIRED_TYPES = ("learning", "learning_evidence")
RESOLVED_BY_SYSTEM = "system"
DOW_CANONICAL = "MTWTFSS"

memories = sa.table(
    "memories",
    sa.column("id", sa.String),
    sa.column("user_id", sa.String),
    sa.column("text", sa.String),
    sa.column("category", sa.String),
    sa.column("domain", sa.String),
    sa.column("kind", sa.String),
    sa.column("schedule", sa.JSON),
    sa.column("source", sa.String),
    sa.column("source_ref_type", sa.String),
    sa.column("source_ref_id", sa.String),
    sa.column("source_quote", sa.String),
    sa.column("status", sa.String),
    sa.column("created_at", sa.DateTime),
    sa.column("updated_at", sa.DateTime),
)

guidelines = sa.table(
    "guidelines",
    sa.column("id", sa.String),
    sa.column("user_id", sa.String),
    sa.column("kind", sa.String),
    sa.column("dow_mask", sa.String),
    sa.column("status", sa.String),
    sa.column("params", sa.JSON),
    sa.column("created_at", sa.DateTime),
)

learnings = sa.table(
    "learnings",
    sa.column("id", sa.String),
    sa.column("user_id", sa.String),
    sa.column("title", sa.Text),
    sa.column("lesson", sa.Text),
    sa.column("status", sa.String),
    sa.column("input_source_id", sa.String),
    sa.column("created_at", sa.DateTime),
)

session_feedback = sa.table(
    "session_feedback",
    sa.column("id", sa.String),
    sa.column("learning_id", sa.String),
    sa.column("note", sa.Text),
    sa.column("created_at", sa.DateTime),
)

suggestions = sa.table(
    "suggestions",
    sa.column("id", sa.String),
    sa.column("type", sa.String),
    sa.column("status", sa.String),
    sa.column("parsed_data", sa.JSON),
    sa.column("resolved_at", sa.DateTime),
)


def _normalize(text: str) -> str:
    return " ".join((text or "").split())


def weekdays_from_mask(mask: str | None) -> list[int] | None:
    """``MTWTFSS`` with ``-`` for off days -> Monday=0 weekdays; every day -> None.

    A mask with no day on (``-------``) gives ``[]``: the guideline never applies.
    """
    mask = (mask or DOW_CANONICAL).ljust(7, "-")[:7]
    days = [index for index, char in enumerate(mask) if char != "-"]
    if len(days) == 7:
        return None
    return days


def lesson_text(title: str | None, lesson: str | None) -> str:
    """ "title: lesson", or the lesson alone when that exceeds the memory's 500 chars."""
    title = _normalize(title or "")
    lesson = _normalize(lesson or "")
    combined = f"{title}: {lesson}" if title and lesson else (lesson or title)
    if len(combined) <= MEMORY_TEXT_MAX:
        return combined
    return (lesson or title)[:MEMORY_TEXT_MAX]


def _minutes_label(minutes) -> str:
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return ""
    if minutes % 60 == 0:
        hours = minutes // 60
        return f"{hours} hour{'s' if hours != 1 else ''}"
    return f"{minutes} minutes"


def _legacy_guideline_text(kind: str | None, params: dict) -> str:
    """Words for a guideline written before guidelines were text-first (7dc4185b)."""
    kind = params.get("kind") or kind
    if kind == "time_budget":
        amount = _minutes_label(params.get("target_minutes"))
        category = str(params.get("category") or "").replace("_", " ")
        period = "a day" if params.get("period") == "daily" else "a week"
        return f"{amount} of {category} {period}" if amount and category else ""
    if kind == "rule":
        start, end = params.get("start_time"), params.get("end_time")
        rule_type = params.get("type")
        if rule_type == "no_meetings_before" and end:
            return f"No meetings before {end}"
        if rule_type == "no_meetings_after" and start:
            return f"No meetings after {start}"
        if rule_type == "protect_block" and start and end:
            return f"Protect {start}-{end}"
    return ""


def _guideline_text(kind: str | None, params) -> str:
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except ValueError:
            params = {}
    if not isinstance(params, dict):
        return ""
    text = _normalize(str(params.get("text") or "")) or _legacy_guideline_text(kind, params)
    return text[:MEMORY_TEXT_MAX]


def _copy(connection, rows: list[dict]) -> None:
    """Insert one active memory per row.

    A row with no text, or whose text matches an active non-private memory of the
    same owner (or an earlier copy), is skipped and logged.
    """
    now = datetime.now(UTC).replace(tzinfo=None)
    taken: set[tuple[str, str]] = {
        (row.user_id, _normalize(row.text).casefold())
        for row in connection.execute(
            sa.select(memories.c.user_id, memories.c.text).where(
                memories.c.status == "active", memories.c.category != "private"
            )
        )
    }
    for row in rows:
        if not row["text"]:
            logger.warning(
                "fold: %s %s has no text; not copied", row["source_ref_type"], row["source_ref_id"]
            )
            continue
        key = (row["user_id"], row["text"].casefold())
        if key in taken:
            logger.info(
                "fold: %s %s matches an existing memory; not copied",
                row["source_ref_type"],
                row["source_ref_id"],
            )
            continue
        taken.add(key)
        values = {
            "id": str(uuid.uuid4()),
            "category": "other",
            "source": "user_stated",
            "status": "active",
            "updated_at": now,
            **row,
        }
        values["created_at"] = values.get("created_at") or now
        connection.execute(sa.insert(memories).values(**values))


def upgrade() -> None:
    connection = op.get_bind()

    guideline_rows = connection.execute(
        sa.select(guidelines)
        .where(guidelines.c.status == "active")
        .order_by(guidelines.c.created_at, guidelines.c.id)
    ).all()
    copies: list[dict] = []
    for row in guideline_rows:
        weekdays = weekdays_from_mask(row.dow_mask)
        copies.append(
            {
                "user_id": row.user_id,
                "text": _guideline_text(row.kind, row.params),
                # Off on every day: kept, but it never loads.
                "domain": "looked_up" if weekdays == [] else "planning",
                "kind": "rule",
                "schedule": {"weekdays": weekdays} if weekdays else sa.null(),
                "source_ref_type": "guideline",
                "source_ref_id": row.id,
                "created_at": row.created_at,
            }
        )

    learning_rows = connection.execute(
        sa.select(learnings)
        .where(learnings.c.status == "active")
        .order_by(learnings.c.created_at, learnings.c.id)
    ).all()
    # A learning saved from block feedback: its newest feedback and note.
    feedback_for: dict[str, tuple[str, str | None]] = {}
    for fb in connection.execute(
        sa.select(session_feedback)
        .where(session_feedback.c.learning_id.is_not(None))
        .order_by(session_feedback.c.created_at, session_feedback.c.id)
    ):
        feedback_for[fb.learning_id] = (fb.id, fb.note)
    for row in learning_rows:
        copy = {
            "user_id": row.user_id,
            "text": lesson_text(row.title, row.lesson),
            "domain": "planning",
            "kind": "lesson",
            "schedule": sa.null(),
            "source_ref_type": "learning",
            "source_ref_id": row.id,
            "created_at": row.created_at,
        }
        if row.id in feedback_for:
            feedback_id, note = feedback_for[row.id]
            copy["source_ref_type"], copy["source_ref_id"] = "session_feedback", feedback_id
            if _normalize(note or ""):
                copy["source_quote"] = _normalize(note)[:1000]
        elif row.input_source_id:
            copy["source"] = "journal_extracted"
            copy["source_ref_type"], copy["source_ref_id"] = "input_source", row.input_source_id
        copies.append(copy)
    _copy(connection, copies)

    pending = connection.execute(
        sa.select(suggestions.c.id, suggestions.c.parsed_data).where(
            suggestions.c.type.in_(RETIRED_TYPES), suggestions.c.status == "pending"
        )
    ).fetchall()
    now = datetime.now(UTC).replace(tzinfo=None)
    for row in pending:
        data = row.parsed_data if isinstance(row.parsed_data, dict) else {}
        connection.execute(
            sa.update(suggestions)
            .where(suggestions.c.id == row.id)
            .values(
                status="dismissed",
                resolved_at=now,
                parsed_data={**data, "resolved_by": RESOLVED_BY_SYSTEM},
            )
        )

    with op.batch_alter_table("session_feedback") as batch:
        batch.drop_column("learning_id")
    op.drop_index("ix_learning_evidence_user_learning_date", table_name="learning_evidence")
    op.drop_table("learning_evidence")
    op.drop_index("ix_learnings_user_status", table_name="learnings")
    op.drop_table("learnings")
    op.drop_index("ix_guidelines_user_status", table_name="guidelines")
    op.drop_index("ix_guidelines_user_id", table_name="guidelines")
    op.drop_table("guidelines")


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
    ]


def downgrade() -> None:
    """Recreate the empty tables and column; copied memories and dismissals stay."""
    op.create_table(
        "guidelines",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=50), nullable=False),
        sa.Column("is_hard", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("dow_mask", sa.String(length=7), server_default="MTWTFSS", nullable=False),
        sa.Column("status", sa.String(length=50), server_default="active", nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_guidelines_user_id", "guidelines", ["user_id"])
    op.create_index("ix_guidelines_user_status", "guidelines", ["user_id", "status"])

    op.create_table(
        "learnings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("lesson", sa.Text(), nullable=False),
        sa.Column("trigger_pattern", sa.Text(), nullable=True),
        sa.Column("reframe", sa.Text(), nullable=True),
        sa.Column("jarvis_reminder", sa.Text(), nullable=True),
        sa.Column("tags", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        *_timestamps(),
        sa.Column("input_source_id", sa.String(length=36), nullable=True),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_learnings_status"),
        sa.ForeignKeyConstraint(
            ["input_source_id"],
            ["input_sources.id"],
            name="fk_learnings_input_source_id_input_sources",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_learnings_user_status", "learnings", ["user_id", "status"])

    op.create_table(
        "learning_evidence",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("learning_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("input_source_id", sa.String(length=36), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("polarity", sa.String(length=20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False
        ),
        sa.CheckConstraint(
            "polarity IN ('followed', 'drifted', 'noticed')",
            name="ck_learning_evidence_polarity",
        ),
        sa.ForeignKeyConstraint(["learning_id"], ["learnings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["input_source_id"], ["input_sources.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_learning_evidence_user_learning_date",
        "learning_evidence",
        ["user_id", "learning_id", "occurred_on"],
    )

    with op.batch_alter_table("session_feedback") as batch:
        batch.add_column(sa.Column("learning_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_session_feedback_learning_id_learnings", "learnings", ["learning_id"], ["id"]
        )
