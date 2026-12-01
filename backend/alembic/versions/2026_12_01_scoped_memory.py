"""memories: scoped memory — ``domain``, ``kind`` and ``source_quote`` (#552, ADR-0060)

A memory's ``domain`` decides when it reaches the model: ``everywhere`` (every turn,
at most 8), ``planning`` / ``money`` / ``health`` / ``food`` (attached to that
domain's tool results) or ``looked_up`` (found only by a search). ``kind`` is the
display label (fact, preference, rule, lesson, private) and ``source_quote`` keeps
the owner's words the memory came from.

Existing rows are backfilled with the brief's fixed mapping (no model involved):

* ``money`` -> money; ``schedule`` -> planning;
* ``preference`` -> everywhere for each owner's newest 8 active preferences, the rest
  (and every forgotten one) looked_up;
* ``person`` / ``home`` / ``other`` / ``private`` -> looked_up.

Kinds: ``preference`` -> preference, ``private`` -> private, everything else fact.
Guidelines and learnings are not copied here (the fold revision does that).

The downgrade drops the three columns and clears any schedule without a time (the
old shape required one), so a rollback reads exactly the old shape.

Revision ID: 2026_12_01_scoped_memory
Revises: 2026_12_01_drop_mental_fitness_logs
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2026_12_01_scoped_memory"
down_revision: str | Sequence[str] | None = "2026_12_01_drop_mental_fitness_logs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Mirrors ``MEMORY_DOMAINS`` / ``MEMORY_KINDS`` in ``app/domains/memory/models.py``.
DOMAINS = ("everywhere", "planning", "money", "health", "food", "looked_up")
KINDS = ("fact", "preference", "rule", "lesson", "private")
DOMAIN_CHECK = "domain IN (" + ", ".join(f"'{d}'" for d in DOMAINS) + ")"
KIND_CHECK = "kind IN (" + ", ".join(f"'{k}'" for k in KINDS) + ")"
EVERYWHERE_LIMIT = 8
# SQLite's batch rebuild cannot reflect this expression index and would silently drop
# it, so both directions drop it first and recreate it after (as the #543 revision did).
PRIVATE_INDEX = "uq_memories_private_active"


def _drop_private_index() -> None:
    op.drop_index(PRIVATE_INDEX, table_name="memories")


def _create_private_index() -> None:
    op.create_index(
        PRIVATE_INDEX,
        "memories",
        ["user_id", "private_field", sa.text("coalesce(private_scope, '')")],
        unique=True,
        sqlite_where=sa.text("category = 'private' AND status = 'active'"),
        postgresql_where=sa.text("category = 'private' AND status = 'active'"),
    )


def upgrade() -> None:
    _drop_private_index()
    with op.batch_alter_table("memories") as batch:
        batch.add_column(
            sa.Column("domain", sa.String(length=12), nullable=False, server_default="looked_up")
        )
        batch.add_column(
            sa.Column("kind", sa.String(length=12), nullable=False, server_default="fact")
        )
        batch.add_column(sa.Column("source_quote", sa.String(length=1000), nullable=True))
        batch.create_check_constraint("ck_memories_domain", DOMAIN_CHECK)
        batch.create_check_constraint("ck_memories_kind", KIND_CHECK)
    _create_private_index()

    op.execute("UPDATE memories SET domain = 'money' WHERE category = 'money'")
    op.execute("UPDATE memories SET domain = 'planning' WHERE category = 'schedule'")
    op.execute("UPDATE memories SET kind = 'preference' WHERE category = 'preference'")
    op.execute("UPDATE memories SET kind = 'private' WHERE category = 'private'")

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, user_id FROM memories "
            "WHERE category = 'preference' AND status = 'active' "
            "ORDER BY user_id, updated_at DESC, created_at DESC, id"
        )
    ).all()
    taken: dict[str, int] = {}
    for row in rows:
        count = taken.get(row.user_id, 0)
        if count >= EVERYWHERE_LIMIT:
            continue
        taken[row.user_id] = count + 1
        connection.execute(
            sa.text("UPDATE memories SET domain = 'everywhere' WHERE id = :id"), {"id": row.id}
        )


def downgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, schedule FROM memories WHERE schedule IS NOT NULL")
    ).all()
    for row in rows:
        schedule = row.schedule
        if isinstance(schedule, str):
            try:
                schedule = json.loads(schedule)
            except ValueError:
                schedule = None
        if not isinstance(schedule, dict) or not schedule.get("time"):
            connection.execute(
                sa.text("UPDATE memories SET schedule = NULL WHERE id = :id"), {"id": row.id}
            )
    _drop_private_index()
    with op.batch_alter_table("memories") as batch:
        batch.drop_constraint("ck_memories_kind", type_="check")
        batch.drop_constraint("ck_memories_domain", type_="check")
        batch.drop_column("source_quote")
        batch.drop_column("kind")
        batch.drop_column("domain")
    _create_private_index()
