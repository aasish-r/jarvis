"""Money: family money — a type that is neither spending nor income

``finance_transactions.direction`` and ``finance_payee_rules.direction`` admit
``family`` (money sent to or received from family). A family row is the one
type that does not say which way the money went, so transactions gain a
nullable ``flow`` (``out`` sent, ``in`` received), and a CHECK keeps the two
together: a family row has a flow and no other row has one.

SQLite cannot alter a CHECK constraint in place, so both tables are rebuilt in
batch mode; the partial unique ``(user_id, source, external_ref)`` index is
re-declared after the rebuild so it stays partial. The downgrade maps family
rows back onto the old vocabulary first (received → income, sent → expense; a
family rule forgets its type) so a rollback cannot fail on live data.

Revision ID: 2026_11_16_finance_family
Revises: 2026_11_16_finance_places_trips
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_16_finance_family"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_account_archived_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_DIRECTIONS = "('expense', 'refund', 'income', 'transfer', 'investment')"
_NEW_DIRECTIONS = "('expense', 'refund', 'income', 'transfer', 'investment', 'family')"
_SOURCE_REF_INDEX = "uq_finance_transactions_user_source_ref"
# A family row always says which way it went; no other row has a side. No row is
# family before this revision, and every flow is new, so existing rows satisfy it.
_FLOW_CHECK = (
    "(direction = 'family' AND flow IS NOT NULL AND flow IN ('out', 'in')) "
    "OR (direction != 'family' AND flow IS NULL)"
)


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
    _drop_source_ref_index()
    with op.batch_alter_table("finance_transactions") as batch:
        batch.add_column(sa.Column("flow", sa.String(length=3), nullable=True))
        batch.drop_constraint("ck_finance_transactions_direction", type_="check")
        batch.create_check_constraint(
            "ck_finance_transactions_direction", f"direction IN {_NEW_DIRECTIONS}"
        )
        batch.create_check_constraint("ck_finance_transactions_flow", _FLOW_CHECK)
    _create_source_ref_index()
    with op.batch_alter_table("finance_payee_rules") as batch:
        batch.drop_constraint("ck_finance_payee_rules_direction", type_="check")
        batch.create_check_constraint(
            "ck_finance_payee_rules_direction",
            f"direction IS NULL OR direction IN {_NEW_DIRECTIONS}",
        )


def downgrade() -> None:
    op.execute("UPDATE finance_payee_rules SET direction = NULL WHERE direction = 'family'")
    with op.batch_alter_table("finance_payee_rules") as batch:
        batch.drop_constraint("ck_finance_payee_rules_direction", type_="check")
        batch.create_check_constraint(
            "ck_finance_payee_rules_direction",
            f"direction IS NULL OR direction IN {_OLD_DIRECTIONS}",
        )
    op.execute(
        "UPDATE finance_transactions SET direction = "
        "CASE WHEN flow = 'in' THEN 'income' ELSE 'expense' END, flow = NULL "
        "WHERE direction = 'family'"
    )
    _drop_source_ref_index()
    with op.batch_alter_table("finance_transactions") as batch:
        batch.drop_constraint("ck_finance_transactions_flow", type_="check")
        batch.drop_constraint("ck_finance_transactions_direction", type_="check")
        batch.create_check_constraint(
            "ck_finance_transactions_direction", f"direction IN {_OLD_DIRECTIONS}"
        )
        batch.drop_column("flow")
    _create_source_ref_index()
