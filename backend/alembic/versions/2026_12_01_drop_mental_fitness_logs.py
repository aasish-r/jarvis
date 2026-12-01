"""Drop mood logging: the ``mental_fitness_logs`` table and its pending bell rows (#550)

The owner removed mood logging (mood / meditation / focus *session* logs) with its
data, no export. This revision:

* sets every pending ``mood`` / ``mental`` suggestion ``dismissed`` with
  ``parsed_data.resolved_by = "system"`` and a resolution timestamp. Those types
  wrote the dropped table; they are also in ``RETIRED_SUGGESTION_TYPES``, so a
  database that has not run this revision already hides them;
* drops ``mental_fitness_logs``.

The downgrade recreates the table exactly as the initial schema created it. The
deleted rows do **not** come back, and the dismissed suggestions stay dismissed
(they are indistinguishable from ones the owner dismissed).

Revision ID: 2026_12_01_drop_mental_fitness_logs
Revises: 2026_11_28_journal_note_settled_line
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_01_drop_mental_fitness_logs"
down_revision: str | Sequence[str] | None = "2026_11_28_journal_note_settled_line"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RETIRED_TYPES = ("mood", "mental")
RESOLVED_BY_SYSTEM = "system"

suggestions = sa.table(
    "suggestions",
    sa.column("id", sa.String),
    sa.column("type", sa.String),
    sa.column("status", sa.String),
    sa.column("parsed_data", sa.JSON),
    sa.column("resolved_at", sa.DateTime),
)


def upgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.select(suggestions.c.id, suggestions.c.parsed_data).where(
            suggestions.c.type.in_(RETIRED_TYPES), suggestions.c.status == "pending"
        )
    ).fetchall()
    now = datetime.now(UTC).replace(tzinfo=None)
    for row in rows:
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
    op.drop_table("mental_fitness_logs")


def downgrade() -> None:
    """Recreate the empty table; deleted rows and dismissed suggestions do not return."""
    op.create_table(
        "mental_fitness_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("session_type", sa.String(length=50), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("mood_score", sa.Integer(), nullable=True),
        sa.Column("energy_level", sa.Integer(), nullable=True),
        sa.Column("distraction_count", sa.Integer(), nullable=True),
        sa.Column("flow_state", sa.Boolean(), nullable=True),
        sa.Column("emotional_notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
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
        sa.ForeignKeyConstraint(["source_id"], ["input_sources.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
