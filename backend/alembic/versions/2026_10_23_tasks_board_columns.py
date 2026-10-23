"""whiteboard columns on tasks: manual rank, note tint, provenance (#219)

The board is a view over tasks, so the only board-specific state lives on the
task. All three columns are nullable and additive: a pre-existing task keeps
NULL, which means "never placed", "automatic zone tint" and "provenance
unknown", so no backfill and no data migration are needed.

- ``board_rank`` — per-user manual order, interpreted at render. NULL sorts
  after ranked cards. Indexed with ``user_id`` for the board's ordered reads.
- ``note_color`` — the optional four-swatch card tint. NULL is automatic; the
  check constraint makes every other colour unstorable.
- ``added_by`` — provenance for the non-colour "Jarvis added this" marker.

Revision ID: 2026_10_23_tasks_board_columns
Revises: 2026_10_22_journal_extraction_snapshot
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_23_tasks_board_columns"
down_revision: str | Sequence[str] | None = "2026_10_22_journal_extraction_snapshot"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BOARD_RANK_INDEX = "ix_tasks_user_id_board_rank"
NOTE_COLOR_CONSTRAINT = "ck_tasks_note_color"
ADDED_BY_CONSTRAINT = "ck_tasks_added_by"


def upgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("board_rank", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("note_color", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("added_by", sa.String(length=20), nullable=True))
        batch.create_check_constraint(
            NOTE_COLOR_CONSTRAINT, "note_color IN ('cream', 'butter', 'clay', 'sage')"
        )
        batch.create_check_constraint(
            ADDED_BY_CONSTRAINT, "added_by IN ('user', 'assistant')"
        )
    op.create_index(BOARD_RANK_INDEX, "tasks", ["user_id", "board_rank"])


def downgrade() -> None:
    op.drop_index(BOARD_RANK_INDEX, table_name="tasks")
    with op.batch_alter_table("tasks") as batch:
        batch.drop_constraint(ADDED_BY_CONSTRAINT, type_="check")
        batch.drop_constraint(NOTE_COLOR_CONSTRAINT, type_="check")
        batch.drop_column("added_by")
        batch.drop_column("note_color")
        batch.drop_column("board_rank")
