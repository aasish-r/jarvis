"""seed food items

Revision ID: 779f4e015617
Revises: 25be61f144ad
Create Date: 2026-05-16 00:09:56.742950

"""
import re
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.domains.fitness.seed_foods import SEED_FOODS


# revision identifiers, used by Alembic.
revision: str = '779f4e015617'  # pragma: allowlist secret
down_revision: Union[str, Sequence[str], None] = '25be61f144ad'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _normalize(name: str) -> str:
    n = name.lower().strip()
    n = re.sub(r"[^a-z0-9 ]+", "", n)
    return re.sub(r"\s+", " ", n)


def upgrade() -> None:
    table = sa.table(
        "food_items",
        sa.column("id"), sa.column("name"), sa.column("name_normalized"),
        sa.column("aliases", sa.JSON), sa.column("serving_weight_g"),
        sa.column("kcal_per_100g"), sa.column("protein_g_per_100g"),
        sa.column("carbs_g_per_100g"), sa.column("fat_g_per_100g"),
        sa.column("fiber_g_per_100g"), sa.column("source"),
        sa.column("source_ref"), sa.column("confidence"),
        sa.column("created_by"),
    )
    rows = []
    for f in SEED_FOODS:
        rows.append({
            "id": str(uuid.uuid4()),
            "name": f["name"],
            "name_normalized": _normalize(f["name"]),
            "aliases": f.get("aliases", []),
            "serving_weight_g": f.get("serving_weight_g", 100),
            "kcal_per_100g": f["kcal_per_100g"],
            "protein_g_per_100g": f.get("protein_g_per_100g"),
            "carbs_g_per_100g": f.get("carbs_g_per_100g"),
            "fat_g_per_100g": f.get("fat_g_per_100g"),
            "fiber_g_per_100g": f.get("fiber_g_per_100g"),
            "source": "seed",
            "source_ref": None,
            "confidence": f.get("confidence", "high"),
            "created_by": None,
        })
    if rows:
        op.bulk_insert(table, rows)


def downgrade() -> None:
    op.execute("DELETE FROM food_items WHERE source = 'seed'")
