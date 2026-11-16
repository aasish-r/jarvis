"""Money T4: AI reads, code verifies — email extraction state (#354)

Additive only. Each Gmail source record gains what the extraction pass learned:
the email ``kind`` (bank_alert, card_alert, upi_alert, merchant_receipt, …), a
short header ``summary`` for the evidence drawer (no body text), the
``extraction_model`` that read it, the structured extraction JSON
Fernet-encrypted (``extraction_encrypted``, kept for receipt enrichment and
reparse) and ``parse_attempts`` so a failing record is retried a bounded number
of times. The prompt version rides in the existing ``parser_version``.

``parse_state`` admits ``processing`` (a record claimed by one extraction pass).
Capture candidates admit the ``investment`` kind and gain ``review_reasons`` (the
JSON list of why a candidate staged). SQLite cannot alter a CHECK in place, so
both tables are rebuilt in batch mode; the downgrade maps the new vocabulary back
(``processing`` → ``pending``, an investment candidate → ``unknown``) before the
old constraints return.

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
_OLD_STATES = "parse_state IN ('pending', 'extracted', 'ignored', 'failed')"
_NEW_STATES = "parse_state IN ('pending', 'processing', 'extracted', 'ignored', 'failed')"


def upgrade() -> None:
    with op.batch_alter_table("finance_source_records") as batch:
        batch.add_column(sa.Column("kind", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("summary", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("extraction_model", sa.String(length=120), nullable=True))
        batch.add_column(sa.Column("extraction_encrypted", sa.LargeBinary(), nullable=True))
        batch.add_column(
            sa.Column("parse_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False)
        )
        batch.drop_constraint("ck_finance_source_records_parse_state", type_="check")
        batch.create_check_constraint("ck_finance_source_records_parse_state", _NEW_STATES)
    with op.batch_alter_table("finance_capture_candidates") as batch:
        batch.add_column(sa.Column("review_reasons", sa.JSON(), nullable=True))
        batch.drop_constraint("ck_finance_capture_candidates_kind", type_="check")
        batch.create_check_constraint("ck_finance_capture_candidates_kind", _NEW_KINDS)


def downgrade() -> None:
    op.execute("UPDATE finance_capture_candidates SET kind = 'unknown' WHERE kind = 'investment'")
    with op.batch_alter_table("finance_capture_candidates") as batch:
        batch.drop_constraint("ck_finance_capture_candidates_kind", type_="check")
        batch.create_check_constraint("ck_finance_capture_candidates_kind", _OLD_KINDS)
        batch.drop_column("review_reasons")
    op.execute(
        "UPDATE finance_source_records SET parse_state = 'pending' "
        "WHERE parse_state = 'processing'"
    )
    with op.batch_alter_table("finance_source_records") as batch:
        batch.drop_constraint("ck_finance_source_records_parse_state", type_="check")
        batch.create_check_constraint("ck_finance_source_records_parse_state", _OLD_STATES)
        for column in (
            "parse_attempts",
            "extraction_encrypted",
            "extraction_model",
            "summary",
            "kind",
        ):
            batch.drop_column(column)
