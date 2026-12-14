"""Generic loan-report migration up/down, its loan-kind CHECK, model and schema (#541, ADR-0057)."""

from datetime import date
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.domains.finance.capture.models import LOAN_KINDS, FinanceLoanReport
from app.domains.finance.schemas import LoanFact, LoanResponse
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_20_finance_loan_accounts"
REVISION = "2026_11_20_finance_loan_reports_generic"

NEW_COLUMNS = {
    "lender_name",
    "loan_kind",
    "emi_minor",
    "next_due_on",
    "interest_rate_percent",
    "facts_json",
}
LONG_LENDER = "Bajaj Finserv Limited"  # > 16 characters


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'loan_generic.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def _insert_report(conn, report_id: str, lender: str, loan_kind: str | None = None) -> None:
    # SQLite does not enforce the foreign keys here, so no parent rows are seeded.
    columns = "id, user_id, source_record_id, lender, status"
    values = ":id, 'u1', :sid, :lender, 'pending'"
    params = {"id": report_id, "sid": f"s-{report_id}", "lender": lender}
    if loan_kind is not None:
        columns += ", loan_kind"
        values += ", :kind"
        params["kind"] = loan_kind
    conn.execute(text(f"INSERT INTO finance_loan_reports ({columns}) VALUES ({values})"), params)


def test_generic_migration_is_the_single_head():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == PARENT_REVISION
    assert len(script.get_heads()) == 1


def test_generic_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, REVISION)
    columns = {c["name"]: c for c in inspect(engine).get_columns("finance_loan_reports")}
    assert set(columns) >= NEW_COLUMNS
    assert all(columns[name]["nullable"] for name in NEW_COLUMNS)
    assert columns["lender"]["type"].length == 80
    assert columns["lender_name"]["type"].length == 120

    with engine.begin() as conn:
        for i, kind in enumerate(LOAN_KINDS):
            _insert_report(conn, f"r{i}", LONG_LENDER, kind)
        _insert_report(conn, "r-null", "HDFC Bank")  # kind unknown is allowed
    with pytest.raises(IntegrityError), engine.begin() as conn:
        _insert_report(conn, "r-bad", "HDFC Bank", "mortgage")

    command.downgrade(config, PARENT_REVISION)
    inspector = inspect(engine)
    columns = {c["name"]: c for c in inspector.get_columns("finance_loan_reports")}
    assert not NEW_COLUMNS & set(columns)
    assert columns["lender"]["type"].length == 16
    assert not any(
        c["name"] == "ck_finance_loan_reports_kind"
        for c in inspector.get_check_constraints("finance_loan_reports")
    )
    with engine.begin() as conn:
        lender = conn.execute(
            text("SELECT lender FROM finance_loan_reports WHERE id = 'r0'")
        ).scalar()
        count = conn.execute(text("SELECT count(*) FROM finance_loan_reports")).scalar()
    assert lender == LONG_LENDER[:16]
    assert count == len(LOAN_KINDS) + 1

    command.upgrade(config, REVISION)  # round-trips


def test_model_matches_the_migration():
    table = FinanceLoanReport.__table__
    assert set(table.columns.keys()) >= NEW_COLUMNS
    assert all(table.columns[name].nullable for name in NEW_COLUMNS)
    assert table.columns["lender"].type.length == 80
    assert table.columns["lender_name"].type.length == 120
    assert table.columns["loan_kind"].type.length == 16
    assert table.columns["interest_rate_percent"].type.length == 16
    checks = {c.name: str(c.sqltext) for c in table.constraints if c.name and "ck_" in c.name}
    kind_check = checks["ck_finance_loan_reports_kind"]
    assert all(f"'{kind}'" in kind_check for kind in LOAN_KINDS)
    assert "ck_finance_loan_reports_status" in checks
    assert max(len(kind) for kind in LOAN_KINDS) <= 16


def test_loan_response_defaults_and_facts():
    loan = LoanResponse(account_id="a1", name="HDFC Home Loan", outstanding_minor=1)
    assert loan.lender_name is None
    assert loan.loan_kind is None
    assert loan.emi_minor is None
    assert loan.next_due_on is None
    assert loan.interest_rate_percent is None
    assert loan.facts == []
    assert loan.low_coverage is False

    full = LoanResponse(
        account_id="a1",
        name="HDFC Home Loan",
        outstanding_minor=1,
        loan_kind="home",
        emi_minor=42_000_00,
        next_due_on=date(2026, 12, 5),
        interest_rate_percent="8.75",
        facts=[{"label": "Tenure remaining", "value": "182 months"}],
    )
    assert full.facts == [LoanFact(label="Tenure remaining", value="182 months")]
    assert full.model_dump()["facts"] == [{"label": "Tenure remaining", "value": "182 months"}]
