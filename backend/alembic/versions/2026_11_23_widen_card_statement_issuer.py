"""Widen ``finance_card_statements.issuer`` to 80 characters (#543)

The generic card reader stores the DKIM signer's display name as the issuer
("Utkarsh Small Finance Bank"), which outgrows the old ``String(16)`` sized for
"hdfc"/"icici". Matches ``statement_formats.issuer``. No data changes.

Revision ID: 2026_11_23_widen_card_statement_issuer
Revises: 2026_11_23_retire_statement_password_bell
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_23_widen_card_statement_issuer"
down_revision: str | Sequence[str] | None = "2026_11_23_retire_statement_password_bell"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("finance_card_statements") as batch:
        batch.alter_column(
            "issuer", existing_type=sa.String(16), type_=sa.String(80), existing_nullable=False
        )


def downgrade() -> None:
    with op.batch_alter_table("finance_card_statements") as batch:
        batch.alter_column(
            "issuer", existing_type=sa.String(80), type_=sa.String(16), existing_nullable=False
        )
