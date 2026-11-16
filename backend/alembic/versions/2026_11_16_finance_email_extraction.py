"""Money T4: AI reads, code verifies — email extraction state (#354)

Additive only. Each Gmail source record gains what the extraction pass learned:
the email ``kind`` (bank_alert, card_alert, upi_alert, merchant_receipt, …), a
short header ``summary`` for the evidence drawer (no body text), the
``extraction_model`` that read it, the structured extraction JSON
Fernet-encrypted (``extraction_encrypted``, kept for receipt enrichment and
reparse) and ``parse_attempts`` so a failing record is retried a bounded number
of times. The prompt version rides in the existing ``parser_version``.

Capture candidates admit the ``investment`` kind. SQLite cannot alter a CHECK in
place, so that table is rebuilt in batch mode; the downgrade maps an investment
candidate back to ``unknown`` before the old constraint returns.

Revision ID: 2026_11_16_finance_email_extraction
Revises: 2026_11_16_finance_richer_ledger
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_16_finance_email_extraction"
down_revision: str | Sequence[str] | None = "2026_11_16_finance_richer_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_KINDS = "kind IN ('expense', 'refund', 'income', 'transfer', 'unknown')"
_NEW_KINDS = "kind IN ('expense', 'refund', 'income', 'transfer', 'investment', 'unknown')"


def upgrade() -> None:
    with op.batch_alter_table("finance_source_records") as batch:
        batch.add_column(sa.Column("kind", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("summary", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("extraction_model", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("extraction_encrypted", sa.LargeBinary(), nullable=True))
        batch.add_column(
            sa.Column("parse_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False)
        )
    with op.batch_alter_table("finance_capture_candidates") as batch:
        batch.drop_constraint("ck_finance_capture_candidates_kind", type_="check")
        batch.create_check_constraint("ck_finance_capture_candidates_kind", _NEW_KINDS)


def downgrade() -> None:
    op.execute("UPDATE finance_capture_candidates SET kind = 'unknown' WHERE kind = 'investment'")
    with op.batch_alter_table("finance_capture_candidates") as batch:
        batch.drop_constraint("ck_finance_capture_candidates_kind", type_="check")
        batch.create_check_constraint("ck_finance_capture_candidates_kind", _OLD_KINDS)
    with op.batch_alter_table("finance_source_records") as batch:
        for column in (
            "parse_attempts",
            "extraction_encrypted",
            "extraction_model",
            "summary",
            "kind",
        ):
            batch.drop_column(column)
