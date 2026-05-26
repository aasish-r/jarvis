"""merge index-cleanup branch (25b6629b967b) into main chain

Revision ID: 2026_05_27_merge_heads
Revises: 1bf22a240991, 25b6629b967b
Create Date: 2026-05-27

"""

from collections.abc import Sequence

revision: str = "2026_05_27_merge_heads"
down_revision: tuple[str, str] = ("1bf22a240991", "25b6629b967b")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
