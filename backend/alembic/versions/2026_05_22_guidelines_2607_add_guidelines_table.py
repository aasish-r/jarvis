"""add guidelines table — Phase 7

Revision ID: guidelines_2607
Revises: rcmp_rollups_2605
Create Date: 2026-05-22

Creates the ``guidelines`` table backing the new ``app/domains/guidelines/`` domain.
Single-table-with-JSON-params shape (CONTEXT D-01/D-02). Forward-compatible with
future ``frequency_budget`` kind — no CHECK constraint on ``kind``.

Indices:
  - ix_guidelines_user_id          : universal user-scoped read pattern
  - ix_guidelines_user_status      : composite for the Phase 9/10/11 hot-path
                                     ``list_guidelines(db, user_id, status='active')``
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "guidelines_2607"  # pragma: allowlist secret
down_revision: str | Sequence[str] | None = "rcmp_rollups_2605"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "guidelines",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=50), nullable=False),
        sa.Column("is_hard", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("dow_mask", sa.String(length=7), nullable=False, server_default="MTWTFSS"),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("params", sa.JSON(), nullable=False),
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
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_guidelines_user_id"),
        "guidelines",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_guidelines_user_status",
        "guidelines",
        ["user_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_guidelines_user_status", table_name="guidelines")
    op.drop_index(op.f("ix_guidelines_user_id"), table_name="guidelines")
    op.drop_table("guidelines")
