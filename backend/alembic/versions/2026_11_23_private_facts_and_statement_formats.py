"""Private facts in Memory, a shared statement-format store, and what a statement waits on (#543)

- ``memories`` gains ``private_field``, ``private_scope`` and ``value_encrypted`` and the
  category ``private`` (CHECKs on the field vocabulary and on the private row's shape),
  plus a partial unique index: one active private fact per (owner, field, scope).
- ``statement_formats``: a global (not owner-scoped) table of password token recipes
  per issuer and document kind.
- ``waiting_on`` (nullable JSON) on ``finance_card_statements``,
  ``finance_loan_reports`` and ``finance_cas_statements``.
- Data: each owner's Statement identity, each card's or loan's
  ``statement_password_encrypted`` and the two CAS passwords are decrypted and written
  as private facts. A card's last four digits become ``card_last4`` scoped to the card
  account with those digits (or, when exactly one card account has no digits and one
  saved number matches none, that account); a number that fits no card is not moved,
  and the bell asks for it when a statement needs it. Nothing that does not decrypt
  is moved. No value is ever logged.

The old columns stay in place, unused (dropped in a follow-up). The downgrade deletes
every private fact and the format store and drops the new columns; the old columns
were never cleared, so a rollback reads exactly what it read before.

Revision ID: 2026_11_23_private_facts_and_statement_formats
Revises: 2026_11_20_finance_loan_reports_generic
"""

import json
import uuid
from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa

from alembic import op
from app.core.secrets import decrypt_secret, encrypt_secret

revision: str = "2026_11_23_private_facts_and_statement_formats"
down_revision: str | Sequence[str] | None = "2026_11_20_finance_loan_reports_generic"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Mirrors ``PRIVATE_FIELDS`` in ``app/domains/memory/models.py``.
PRIVATE_FIELDS = (
    "first_name",
    "last_name",
    "date_of_birth",
    "pan",
    "mobile",
    "card_last4",
    "customer_id",
    "statement_password",
)
OLD_CATEGORY = "category IN ('person', 'schedule', 'preference', 'home', 'money', 'other')"
NEW_CATEGORY = (
    "category IN ('person', 'schedule', 'preference', 'home', 'money', 'other', 'private')"
)
PRIVATE_FIELD_CHECK = (
    "private_field IS NULL OR private_field IN ("
    + ", ".join(f"'{f}'" for f in PRIVATE_FIELDS)
    + ")"
)
PRIVATE_SHAPE_CHECK = (
    "(category = 'private' AND private_field IS NOT NULL AND value_encrypted IS NOT NULL)"
    " OR (category != 'private' AND private_field IS NULL AND private_scope IS NULL"
    " AND value_encrypted IS NULL)"
)
PRIVATE_INDEX = "uq_memories_private_active"
WAITING_TABLES = ("finance_card_statements", "finance_loan_reports", "finance_cas_statements")

IDENTITY_LABELS = {
    "first_name": "First name",
    "last_name": "Last name",
    "date_of_birth": "Date of birth",
    "pan": "PAN",
    "mobile": "Mobile number",
}
CAS_SCOPES = {
    "cas_depository_password_encrypted": ("cas:depository", "CAS password (NSDL / CDSL)"),
    "cas_rta_password_encrypted": ("cas:rta", "CAS password (CAMS / KFintech)"),
}


def upgrade() -> None:
    with op.batch_alter_table("memories") as batch:
        batch.add_column(sa.Column("private_field", sa.String(length=24), nullable=True))
        batch.add_column(sa.Column("private_scope", sa.String(length=80), nullable=True))
        batch.add_column(sa.Column("value_encrypted", sa.LargeBinary(), nullable=True))
        batch.drop_constraint("ck_memories_category", type_="check")
        batch.create_check_constraint("ck_memories_category", NEW_CATEGORY)
        batch.create_check_constraint("ck_memories_private_field", PRIVATE_FIELD_CHECK)
        batch.create_check_constraint("ck_memories_private_shape", PRIVATE_SHAPE_CHECK)
    op.create_index(
        PRIVATE_INDEX,
        "memories",
        ["user_id", "private_field", sa.text("coalesce(private_scope, '')")],
        unique=True,
        sqlite_where=sa.text("category = 'private' AND status = 'active'"),
        postgresql_where=sa.text("category = 'private' AND status = 'active'"),
    )

    op.create_table(
        "statement_formats",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("issuer", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("recipe", sa.JSON(), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("source_url", sa.String(length=500), nullable=True),
        sa.Column("origin", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="candidate", nullable=False),
        sa.Column("researched_at", sa.DateTime(), nullable=True),
        sa.Column("verified_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.CheckConstraint("kind IN ('card', 'loan', 'cas')", name="ck_statement_formats_kind"),
        sa.CheckConstraint(
            "origin IN ('seed', 'research', 'learned')", name="ck_statement_formats_origin"
        ),
        sa.CheckConstraint(
            "status IN ('candidate', 'verified', 'failed')", name="ck_statement_formats_status"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_statement_formats_issuer_kind", "statement_formats", ["issuer", "kind", "status"]
    )

    for table in WAITING_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("waiting_on", sa.JSON(), nullable=True))

    _move_secrets_to_private_facts(op.get_bind())


def downgrade() -> None:
    for table in reversed(WAITING_TABLES):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("waiting_on")
    op.drop_index("ix_statement_formats_issuer_kind", table_name="statement_formats")
    op.drop_table("statement_formats")
    op.drop_index(PRIVATE_INDEX, table_name="memories")
    op.execute("DELETE FROM memories WHERE category = 'private'")
    with op.batch_alter_table("memories") as batch:
        batch.drop_constraint("ck_memories_private_shape", type_="check")
        batch.drop_constraint("ck_memories_private_field", type_="check")
        batch.drop_constraint("ck_memories_category", type_="check")
        batch.create_check_constraint("ck_memories_category", OLD_CATEGORY)
        batch.drop_column("value_encrypted")
        batch.drop_column("private_scope")
        batch.drop_column("private_field")


# --- Data step ----------------------------------------------------------------


def _decrypt(ciphertext: bytes | None) -> str | None:
    if not ciphertext:
        return None
    try:
        return decrypt_secret(ciphertext)
    except Exception:  # noqa: BLE001 - a rotated secret is not moved
        return None


def _card_label(name: str) -> str:
    return name if "card" in name.lower() else f"{name} card"


def _insert(connection, user_id: str, field: str, scope: str | None, label: str, value: str):
    connection.execute(
        sa.text(
            "INSERT INTO memories (id, user_id, text, category, source, status,"
            " private_field, private_scope, value_encrypted)"
            " VALUES (:id, :user_id, :text, 'private', 'user_stated', 'active',"
            " :field, :scope, :value)"
        ),
        {
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "text": label[:500],
            "field": field,
            "scope": scope,
            "value": encrypt_secret(value),
        },
    )


def _identity(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _move_secrets_to_private_facts(connection) -> None:
    accounts: dict[str, list] = {}
    for row in connection.execute(
        sa.text(
            "SELECT id, user_id, name, kind, last4, statement_password_encrypted"
            " FROM finance_accounts ORDER BY created_at, id"
        )
    ):
        accounts.setdefault(row.user_id, []).append(row)

    settings = connection.execute(
        sa.text(
            "SELECT user_id, statement_identity_encrypted, cas_depository_password_encrypted,"
            " cas_rta_password_encrypted FROM finance_settings"
        )
    ).fetchall()
    for row in settings:
        user_id = row.user_id
        data = _identity(_decrypt(row.statement_identity_encrypted))
        for field, label in IDENTITY_LABELS.items():
            value = data.get(field)
            if not isinstance(value, str) or not value.strip():
                continue
            if field == "date_of_birth":
                try:
                    value = date.fromisoformat(value).isoformat()
                except ValueError:
                    continue
            _insert(connection, user_id, field, None, label, value)
        _move_card_last4s(connection, user_id, data.get("card_last4s"), accounts.get(user_id, []))
        for column, (scope, label) in CAS_SCOPES.items():
            password = _decrypt(getattr(row, column))
            if password:
                _insert(connection, user_id, "statement_password", scope, label, password)

    for user_id, rows in accounts.items():
        for account in rows:
            password = _decrypt(account.statement_password_encrypted)
            if password:
                label = f"{account.name} statement password"
                _insert(connection, user_id, "statement_password", account.id, label, password)


def _move_card_last4s(connection, user_id: str, saved, rows: list) -> None:
    if not isinstance(saved, list):
        return
    digits = [d for d in dict.fromkeys(saved) if isinstance(d, str) and len(d) == 4]
    cards = [a for a in rows if a.kind == "credit_card"]
    placed: set[str] = set()
    unmatched: list[str] = []
    for last4 in digits:
        card = next((a for a in cards if a.last4 == last4 and a.id not in placed), None)
        if card is None:
            unmatched.append(last4)
            continue
        placed.add(card.id)
        _insert(connection, user_id, "card_last4", card.id, _card_label(card.name), last4)
    blank = [a for a in cards if not a.last4 and a.id not in placed]
    if len(unmatched) == 1 and len(blank) == 1:
        card = blank[0]
        _insert(connection, user_id, "card_last4", card.id, _card_label(card.name), unmatched[0])
