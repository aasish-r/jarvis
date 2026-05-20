"""make food_items.serving_weight_g nullable

Revision ID: sw_nullable_2605
Revises: 04a1add_portion
Create Date: 2026-05-20

Background: prior schema set `serving_weight_g NOT NULL DEFAULT 100`, which
caused LLM-fabricated rows for foods like `chapati` to silently inherit a
serving weight of 100g — inflating downstream `qty * piece -> grams` math
(e.g. 2 chapati = 200g instead of ~80g).

After this migration, the column is nullable. The LLM food-lookup tier writes
the model's stated `serving_weight_g` or NULL when none is meaningful, and
`to_grams_async()` fails loud (returns None) when both the unit table and the
food's serving_weight_g are absent — the meal is then routed to the bell as
a pending suggestion instead of producing a wrong-but-plausible total.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "sw_nullable_2605"  # pragma: allowlist secret
down_revision: str | Sequence[str] | None = "04a1add_portion"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("food_items") as batch:
        batch.alter_column(
            "serving_weight_g",
            existing_type=sa.Float(),
            nullable=True,
            server_default=None,
        )


def downgrade() -> None:
    with op.batch_alter_table("food_items") as batch:
        batch.alter_column(
            "serving_weight_g",
            existing_type=sa.Float(),
            nullable=False,
            server_default=sa.text("100"),
        )
