"""Money v1: the finance ledger, itemised Available inputs and task plans (#326)

Creates the owner-scoped finance tables. Amounts are integer minor units
(paise); dates are the user's local dates. ``finance_transactions.task_id`` is a
detached string with deliberately no foreign key, so the tasks domain's 30-day
purge can never cascade the owner's financial history (ADR-0054). The partial
unique index over ``(user_id, source, external_ref)`` is the capture idempotency
key; manual rows leave ``external_ref`` NULL and are unaffected.

Revision ID: 2026_10_30_finance_ledger
Revises: 2026_10_30_comments_note_parent
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_10_30_finance_ledger"
down_revision: str | Sequence[str] | None = "2026_10_30_comments_note_parent"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CURRENCY_DEFAULT = "INR"


def upgrade() -> None:
    op.create_table(
        "finance_accounts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("institution", sa.String(length=120), nullable=True),
        sa.Column("last4", sa.String(length=4), nullable=True),
        sa.Column("balance_minor", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=_CURRENCY_DEFAULT,
            nullable=False,
        ),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("0"), nullable=False),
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
        sa.CheckConstraint("kind IN ('bank', 'credit_card')", name="ck_finance_accounts_kind"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_finance_accounts_user_kind", "finance_accounts", ["user_id", "kind"])

    op.create_table(
        "finance_heads",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("0"), nullable=False),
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
        sa.UniqueConstraint("user_id", "name", name="uq_finance_heads_user_name"),
    )
    op.create_index("ix_finance_heads_user_sort", "finance_heads", ["user_id", "sort_order"])

    op.create_table(
        "finance_transactions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("my_share_minor", sa.Integer(), nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=_CURRENCY_DEFAULT,
            nullable=False,
        ),
        sa.Column(
            "direction",
            sa.String(length=20),
            server_default="expense",
            nullable=False,
        ),
        sa.Column("one_off", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("head_id", sa.String(length=36), nullable=True),
        sa.Column("account_id", sa.String(length=36), nullable=True),
        sa.Column("merchant", sa.String(length=200), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=20), server_default="manual", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="posted", nullable=False),
        sa.Column("external_ref", sa.String(length=200), nullable=True),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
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
        sa.CheckConstraint(
            "direction IN ('expense', 'refund', 'income', 'transfer')",
            name="ck_finance_transactions_direction",
        ),
        sa.CheckConstraint(
            "source IN ('manual', 'gmail', 'phone', 'sms', 'import')",
            name="ck_finance_transactions_source",
        ),
        sa.CheckConstraint(
            "status IN ('posted', 'needs_review')",
            name="ck_finance_transactions_status",
        ),
        sa.CheckConstraint(
            "amount_minor >= 0 AND my_share_minor >= 0 AND my_share_minor <= amount_minor",
            name="ck_finance_transactions_amounts",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["head_id"], ["finance_heads.id"]),
        sa.ForeignKeyConstraint(["account_id"], ["finance_accounts.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_finance_transactions_user_date",
        "finance_transactions",
        ["user_id", "occurred_on"],
    )
    op.create_index(
        "ix_finance_transactions_user_head",
        "finance_transactions",
        ["user_id", "head_id"],
    )
    op.create_index(
        "ix_finance_transactions_user_account",
        "finance_transactions",
        ["user_id", "account_id"],
    )
    op.create_index(
        "ix_finance_transactions_user_task",
        "finance_transactions",
        ["user_id", "task_id"],
    )
    op.create_index(
        "uq_finance_transactions_user_source_ref",
        "finance_transactions",
        ["user_id", "source", "external_ref"],
        unique=True,
        sqlite_where=sa.text("external_ref IS NOT NULL"),
    )
    op.create_index("ix_finance_transactions_head_id", "finance_transactions", ["head_id"])
    op.create_index("ix_finance_transactions_account_id", "finance_transactions", ["account_id"])

    op.create_table(
        "finance_task_budgets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("planned_minor", sa.Integer(), nullable=False),
        sa.Column("planned_head_id", sa.String(length=36), nullable=True),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=_CURRENCY_DEFAULT,
            nullable=False,
        ),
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
        sa.ForeignKeyConstraint(["planned_head_id"], ["finance_heads.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "task_id", name="uq_finance_task_budgets_user_task"),
    )
    op.create_index(
        "ix_finance_task_budgets_user_task",
        "finance_task_budgets",
        ["user_id", "task_id"],
    )

    op.create_table(
        "finance_bills",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("recurrence", sa.String(length=20), server_default="none", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.Column("head_id", sa.String(length=36), nullable=True),
        sa.Column("account_id", sa.String(length=36), nullable=True),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=_CURRENCY_DEFAULT,
            nullable=False,
        ),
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
        sa.CheckConstraint("recurrence IN ('none', 'monthly')", name="ck_finance_bills_recurrence"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["head_id"], ["finance_heads.id"]),
        sa.ForeignKeyConstraint(["account_id"], ["finance_accounts.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_finance_bills_user_active", "finance_bills", ["user_id", "is_active"])

    op.create_table(
        "finance_settings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("payday_day", sa.Integer(), server_default="29", nullable=False),
        sa.Column("buffer_minor", sa.Integer(), server_default="1000000", nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=_CURRENCY_DEFAULT,
            nullable=False,
        ),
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
        sa.CheckConstraint("payday_day BETWEEN 1 AND 31", name="ck_finance_settings_payday_day"),
        sa.CheckConstraint("buffer_minor >= 0", name="ck_finance_settings_buffer"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_finance_settings_user"),
    )


def downgrade() -> None:
    op.drop_table("finance_settings")
    op.drop_table("finance_bills")
    op.drop_table("finance_task_budgets")
    op.drop_table("finance_transactions")
    op.drop_table("finance_heads")
    op.drop_table("finance_accounts")
