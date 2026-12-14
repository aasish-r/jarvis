"""Private-facts migration up/down on a scratch DB (#543, AC2 data side)."""

import json
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.core.secrets import decrypt_secret, encrypt_secret
from tests.migration_db import upgrade_cached

PAN = "ABCDE1234F"  # a fixture PAN  # pragma: allowlist secret

PARENT_REVISION = "2026_11_20_finance_loan_reports_generic"
REVISION = "2026_11_23_private_facts_and_statement_formats"
WAITING_TABLES = ("finance_card_statements", "finance_loan_reports", "finance_cas_statements")


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'private.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _seed(engine) -> None:
    identity = {
        "first_name": "Asha",
        "last_name": "Rao",
        "date_of_birth": "1990-04-07",
        "pan": PAN,
        "mobile": "9876543210",
        "card_last4s": ["1234", "9999"],
    }
    with engine.begin() as connection:
        for user in ("u1", "u2"):
            connection.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, name, preferences)"
                    " VALUES (:id, :email, 'x', 'n', '{}')"
                ),
                {"id": user, "email": f"{user}@example.com"},
            )
        connection.execute(
            text(
                "INSERT INTO finance_settings (id, user_id, statement_identity_encrypted,"
                " cas_depository_password_encrypted, cas_rta_password_encrypted)"
                " VALUES ('s1', 'u1', :identity, :depository, :rta)"
            ),
            {
                "identity": encrypt_secret(json.dumps(identity)),
                "depository": encrypt_secret(PAN),
                "rta": encrypt_secret("cams pass"),
            },
        )
        # A second owner whose blob no longer decrypts: nothing moves, nothing fails.
        connection.execute(
            text(
                "INSERT INTO finance_settings (id, user_id, statement_identity_encrypted)"
                " VALUES ('s2', 'u2', :identity)"
            ),
            {"identity": b"not-a-fernet-token"},
        )
        rows = (
            ("card-1", "u1", "HDFC Regalia", "credit_card", "1234", None),
            ("card-2", "u1", "SBI Card", "credit_card", None, None),
            ("loan-1", "u1", "Bajaj Finserv loan", "loan", "4321", "loan secret"),
            ("bank-1", "u1", "HDFC Savings", "bank", "1234", None),
        )
        for account_id, user, name, kind, last4, password in rows:
            connection.execute(
                text(
                    "INSERT INTO finance_accounts (id, user_id, name, kind, last4,"
                    " statement_password_encrypted) VALUES (:id, :user, :name, :kind, :last4, :pw)"
                ),
                {
                    "id": account_id,
                    "user": user,
                    "name": name,
                    "kind": kind,
                    "last4": last4,
                    "pw": encrypt_secret(password) if password else None,
                },
            )
        connection.execute(
            text(
                "INSERT INTO memories (id, user_id, text, category) VALUES ('m0', 'u1', 'x', 'home')"
            )
        )


def _facts(engine, user_id: str) -> dict[tuple[str, str | None], tuple[str, str]]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT private_field, private_scope, text, value_encrypted, status, source"
                " FROM memories WHERE user_id = :u AND category = 'private'"
            ),
            {"u": user_id},
        ).fetchall()
    assert all(r.status == "active" and r.source == "user_stated" for r in rows)
    return {
        (r.private_field, r.private_scope): (r.text, decrypt_secret(r.value_encrypted))
        for r in rows
    }


def test_the_migration_is_the_single_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT_REVISION
    # A later #543 data migration may sit on top; there is still one head.
    assert len(script.get_heads()) == 1


def test_up_moves_every_secret_into_private_facts(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    _seed(engine)
    command.upgrade(config, REVISION)

    facts = _facts(engine, "u1")
    assert facts == {
        ("first_name", None): ("First name", "Asha"),
        ("last_name", None): ("Last name", "Rao"),
        ("date_of_birth", None): ("Date of birth", "1990-04-07"),
        ("pan", None): ("PAN", PAN),
        ("mobile", None): ("Mobile number", "9876543210"),
        # 1234 is the HDFC card's own digits; 9999 is the one number left for the one
        # card with no digits (more than one of either would be a guess: not moved).
        ("card_last4", "card-1"): ("HDFC Regalia card", "1234"),
        ("card_last4", "card-2"): ("SBI Card", "9999"),
        ("statement_password", "loan-1"): ("Bajaj Finserv loan statement password", "loan secret"),
        ("statement_password", "cas:depository"): (
            "CAS password (NSDL / CDSL)",
            PAN,
        ),
        ("statement_password", "cas:rta"): ("CAS password (CAMS / KFintech)", "cams pass"),
    }
    # No label carries a value it stands for (bar the card's digits already on the account).
    secrets = {
        "Asha",
        "Rao",
        "1990",
        PAN,
        "9876543210",
        "loan secret",
        "cams pass",
    }
    assert not any(s in label for label, _ in facts.values() for s in secrets)
    assert _facts(engine, "u2") == {}

    # The old columns stay, untouched, so statements that opened before still can.
    inspector = inspect(engine)
    assert "statement_identity_encrypted" in {
        c["name"] for c in inspector.get_columns("finance_settings")
    }
    with engine.connect() as connection:
        kept = connection.execute(
            text("SELECT statement_password_encrypted FROM finance_accounts WHERE id = 'loan-1'")
        ).scalar_one()
    assert decrypt_secret(kept) == "loan secret"

    for table in WAITING_TABLES:
        assert "waiting_on" in {c["name"] for c in inspector.get_columns(table)}
    columns = {c["name"] for c in inspector.get_columns("statement_formats")}
    assert {
        "issuer",
        "kind",
        "recipe",
        "label",
        "source_url",
        "origin",
        "status",
        "researched_at",
        "verified_at",
    } <= columns
    assert "user_id" not in columns  # shared by every owner: holds no personal data


def test_constraints_hold_one_active_fact_and_the_vocabulary(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    _seed(engine)
    command.upgrade(config, REVISION)
    insert = text(
        "INSERT INTO memories (id, user_id, text, category, status, private_field,"
        " private_scope, value_encrypted) VALUES (:id, 'u1', 'x', :cat, 'active', :f, :s, :v)"
    )

    def attempt(**values):
        with engine.begin() as connection:
            connection.execute(insert, {"cat": "private", "s": None, "v": b"v", **values})

    with pytest.raises(IntegrityError):
        attempt(id="dup", f="pan")  # a second active PAN
    with pytest.raises(IntegrityError):
        attempt(id="bad", f="aadhaar")  # outside the vocabulary
    with pytest.raises(IntegrityError):
        attempt(id="novalue", f="customer_id", s="HDFC Bank", v=None)
    with pytest.raises(IntegrityError):
        attempt(id="leak", f="pan", cat="home")  # a plain memory never holds a value
    attempt(id="ok", f="customer_id", s="HDFC Bank")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO statement_formats (id, issuer, kind, recipe, label, origin)"
                " VALUES ('f', 'SBI Card', 'card', '[]', 'x', 'guess')"
            )
        )


def test_down_removes_private_facts_and_restores_the_old_schema(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)
    upgrade_cached(config, PARENT_REVISION)
    _seed(engine)
    command.upgrade(config, REVISION)
    command.downgrade(config, PARENT_REVISION)

    inspector = inspect(engine)
    assert "statement_formats" not in inspector.get_table_names()
    assert not {"private_field", "private_scope", "value_encrypted"} & {
        c["name"] for c in inspector.get_columns("memories")
    }
    for table in WAITING_TABLES:
        assert "waiting_on" not in {c["name"] for c in inspector.get_columns(table)}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM memories")).scalars().all() == ["m0"]
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memories (id, user_id, text, category) VALUES ('p', 'u1', 'x', 'private')"
            )
        )
    # Upgrading again moves the same facts once more.
    command.upgrade(config, REVISION)
    assert len(_facts(engine, "u1")) == 10
