"""Dismiss the retired ``finance_statement_password`` bell rows (#543)

``statement_unlock`` replaced the ``finance_statement_password`` bell type. Its rows
are already hidden from the pending list and count (``RETIRED_SUGGESTION_TYPES``),
but a still-pending one was never closed. Every pending row is set ``dismissed``
with ``parsed_data.resolved_by = "system"`` and a resolution timestamp, so nothing
can re-surface it. ``parsed_data`` never held a value, and nothing is logged.

The downgrade is a no-op: the dismissed rows are indistinguishable from ones the
owner dismissed, and the old bell would re-raise anything still locked.

Revision ID: 2026_11_23_retire_statement_password_bell
Revises: 2026_11_23_private_facts_and_statement_formats
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "2026_11_23_retire_statement_password_bell"
down_revision: str | Sequence[str] | None = "2026_11_23_private_facts_and_statement_formats"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RETIRED_TYPE = "finance_statement_password"  # pragma: allowlist secret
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
            suggestions.c.type == RETIRED_TYPE, suggestions.c.status == "pending"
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


def downgrade() -> None:
    """No-op: the dismissed rows stay dismissed."""
