"""Money T2: a richer ledger — investments, titles, tags, payee rules (#352)

Additive only. Transactions gain a human ``title``, normalised ``tags`` (a JSON
list), the ``counterparty``, the other own account of a transfer
(``counter_account_id``), a normalised ``place``, the inline review question and
its one-tap ``review_options`` (JSON), and the ``user_edited`` marker that blocks
automated overwrite. ``direction`` admits ``investment``. Accounts gain the
``discovered`` state and ``balance_as_of`` and the ``investment`` kind. A new
owner-scoped ``finance_payee_rules`` table maps a normalised payee key to a Head,
type, tags and title.

SQLite cannot alter a CHECK constraint in place, so both tables are rebuilt in
batch mode; the partial unique ``(user_id, source, external_ref)`` index is
re-declared after the rebuild so it stays partial. The downgrade maps rows that
use the new vocabulary back onto the old one (investment → transfer, an
investment account → an *archived* bank account, so a platform balance never
joins Available) before the old constraints return, so a rollback cannot fail
on live data.

Revision ID: 2026_11_16_finance_richer_ledger
Revises: 2026_11_16_finance_gmail_capture
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_16_finance_richer_ledger"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_gmail_capture"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_DIRECTIONS = "direction IN ('expense', 'refund', 'income', 'transfer')"
_NEW_DIRECTIONS = "direction IN ('expense', 'refund', 'income', 'transfer', 'investment')"
_OLD_KINDS = "kind IN ('bank', 'credit_card')"
_NEW_KINDS = "kind IN ('bank', 'credit_card', 'investment')"
_SOURCE_REF_INDEX = "uq_finance_transactions_user_source_ref"


def _drop_source_ref_index() -> None:
    op.drop_index(_SOURCE_REF_INDEX, table_name="finance_transactions")


def _create_source_ref_index() -> None:
    op.create_index(
        _SOURCE_REF_INDEX,
        "finance_transactions",
        ["user_id", "source", "external_ref"],
        unique=True,
        sqlite_where=sa.text("external_ref IS NOT NULL"),
    )


def upgrade() -> None:
    with op.batch_alter_table("finance_accounts") as batch:
        batch.add_column(
            sa.Column("discovered", sa.Boolean(), server_default=sa.text("0"), nullable=False)
        )
        batch.add_column(sa.Column("balance_as_of", sa.DateTime(), nullable=True))
        batch.drop_constraint("ck_finance_accounts_kind", type_="check")
        batch.create_check_constraint("ck_finance_accounts_kind", _NEW_KINDS)

    # The partial index does not survive a batch rebuild as partial on every
    # SQLAlchemy version, so it is dropped first and re-declared explicitly.
    _drop_source_ref_index()
    with op.batch_alter_table("finance_transactions") as batch:
        batch.add_column(sa.Column("title", sa.String(length=200), nullable=True))
        batch.add_column(sa.Column("tags", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("counterparty", sa.String(length=200), nullable=True))
        batch.add_column(sa.Column("counter_account_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("place", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("review_question", sa.String(length=500), nullable=True))
        batch.add_column(sa.Column("review_options", sa.JSON(), nullable=True))
        batch.add_column(
            sa.Column("user_edited", sa.Boolean(), server_default=sa.text("0"), nullable=False)
        )
        batch.create_foreign_key(
            "fk_finance_transactions_counter_account_id",
            "finance_accounts",
            ["counter_account_id"],
            ["id"],
        )
        batch.drop_constraint("ck_finance_transactions_direction", type_="check")
        batch.create_check_constraint("ck_finance_transactions_direction", _NEW_DIRECTIONS)
    _create_source_ref_index()

    op.create_table(
        "finance_payee_rules",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("match_key", sa.String(length=200), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("head_id", sa.String(length=36), nullable=True),
        sa.Column("direction", sa.String(length=20), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=True),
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
            "direction IS NULL OR "
            "direction IN ('expense', 'refund', 'income', 'transfer', 'investment')",
            name="ck_finance_payee_rules_direction",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["head_id"], ["finance_heads.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "match_key", name="uq_finance_payee_rules_user_key"),
    )


def downgrade() -> None:
    op.drop_table("finance_payee_rules")

    op.execute(
        "UPDATE finance_transactions SET direction = 'transfer' WHERE direction = 'investment'"
    )
    _drop_source_ref_index()
    with op.batch_alter_table("finance_transactions") as batch:
        batch.drop_constraint("ck_finance_transactions_direction", type_="check")
        batch.create_check_constraint("ck_finance_transactions_direction", _OLD_DIRECTIONS)
        batch.drop_constraint("fk_finance_transactions_counter_account_id", type_="foreignkey")
        for column in (
            "user_edited",
            "review_options",
            "review_question",
            "place",
            "counter_account_id",
            "counterparty",
            "tags",
            "title",
        ):
            batch.drop_column(column)
    _create_source_ref_index()

    # A platform must not become money on hand: it returns as an archived bank.
    op.execute(
        "UPDATE finance_accounts SET kind = 'bank', is_archived = 1 WHERE kind = 'investment'"
    )
    with op.batch_alter_table("finance_accounts") as batch:
        batch.drop_constraint("ck_finance_accounts_kind", type_="check")
        batch.create_check_constraint("ck_finance_accounts_kind", _OLD_KINDS)
        batch.drop_column("balance_as_of")
        batch.drop_column("discovered")
