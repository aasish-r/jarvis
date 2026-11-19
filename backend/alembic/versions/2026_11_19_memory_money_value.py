"""memories: the money category, the finance_note source and a source reference

A purchase comment that states a durable spending value is distilled into a
Memory (ADR-0048 addendum). The fact is self-authored, so it carries where it
came from: ``source_ref_type`` + ``source_ref_id`` (``finance_transaction`` + the
Expense id) with an index for the drawer's receipt lookup. The category and
source CHECK constraints admit ``money`` / ``finance_note``.

SQLite cannot alter a CHECK in place, so the table is rebuilt in batch mode. The
downgrade drops the finance-note facts and maps ``money`` back to ``other`` first
so a rollback cannot fail on live data.

Revision ID: 2026_11_19_memory_money_value
Revises: 2026_11_16_finance_family
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_19_memory_money_value"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_family"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_CATEGORY = "category IN ('person', 'schedule', 'preference', 'home', 'other')"
NEW_CATEGORY = "category IN ('person', 'schedule', 'preference', 'home', 'money', 'other')"
OLD_SOURCE = "source IN ('user_stated', 'journal_extracted')"
NEW_SOURCE = "source IN ('user_stated', 'journal_extracted', 'finance_note')"
REF_INDEX = "ix_memories_user_source_ref"


def upgrade() -> None:
    with op.batch_alter_table("memories") as batch:
        batch.add_column(sa.Column("source_ref_type", sa.String(length=30), nullable=True))
        batch.add_column(sa.Column("source_ref_id", sa.String(length=36), nullable=True))
        batch.drop_constraint("ck_memories_category", type_="check")
        batch.drop_constraint("ck_memories_source", type_="check")
        batch.create_check_constraint("ck_memories_category", NEW_CATEGORY)
        batch.create_check_constraint("ck_memories_source", NEW_SOURCE)
    op.create_index(REF_INDEX, "memories", ["user_id", "source_ref_type", "source_ref_id"])


def downgrade() -> None:
    op.drop_index(REF_INDEX, table_name="memories")
    op.execute("DELETE FROM memories WHERE source = 'finance_note'")
    op.execute("UPDATE memories SET category = 'other' WHERE category = 'money'")
    with op.batch_alter_table("memories") as batch:
        batch.drop_constraint("ck_memories_category", type_="check")
        batch.drop_constraint("ck_memories_source", type_="check")
        batch.create_check_constraint("ck_memories_category", OLD_CATEGORY)
        batch.create_check_constraint("ck_memories_source", OLD_SOURCE)
        batch.drop_column("source_ref_id")
        batch.drop_column("source_ref_type")
