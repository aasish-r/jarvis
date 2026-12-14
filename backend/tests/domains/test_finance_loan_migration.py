"""Loan-account migration up/down on a scratch DB, and the shortfall helper (#541)."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.domains.finance.capture.models import FinanceLoanReport
from app.domains.finance.models import ACCOUNT_KINDS
from app.domains.finance.schemas import LoanResponse, LoansResponse, is_short
from tests.migration_db import upgrade_cached

PARENT_REVISION = "2026_11_19_finance_dismissed_suggestions"
REVISION = "2026_11_20_finance_loan_accounts"

REPORT_FIGURES = {
    "account_ref",
    "sanction_minor",
    "outstanding_minor",
    "outstanding_interest_minor",
    "outstanding_charges_minor",
    "drawing_power_minor",
    "available_for_disbursement_minor",
    "shortfall_minor",
    "dp_to_loan_percent",
    "pledged_value_minor",
    "as_of",
}

_INSERT = (
    "INSERT INTO finance_accounts (id, user_id, name, kind, balance_minor, currency, "
    "is_archived, discovered, created_at, updated_at) VALUES "
    "(:id, 'u1', 'Bajaj LAS', :kind, 50000000, 'INR', 0, 1, '2026-11-20', '2026-11-20')"
)


def _config(tmp_path: Path) -> tuple[Config, str]:
    backend_dir = Path(__file__).parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    url = f"sqlite:///{tmp_path / 'loan.db'}"
    config.set_main_option("sqlalchemy.url", url)
    return config, url


def test_loan_migration_is_on_the_single_chain():
    backend_dir = Path(__file__).parents[2]
    script = ScriptDirectory.from_config(Config(str(backend_dir / "alembic.ini")))
    revision = script.get_revision(REVISION)
    assert revision is not None
    assert revision.down_revision == PARENT_REVISION
    heads = script.get_heads()
    assert len(heads) == 1
    assert REVISION in {rev.revision for rev in script.iterate_revisions(heads[0], "base")}


def test_loan_migration_up_and_down(tmp_path):
    config, url = _config(tmp_path)
    engine = create_engine(url)

    upgrade_cached(config, PARENT_REVISION)
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text(_INSERT), {"id": "a0", "kind": "loan"})
    assert "finance_loan_reports" not in inspect(engine).get_table_names()

    command.upgrade(config, REVISION)
    with engine.begin() as conn:
        conn.execute(text(_INSERT), {"id": "a1", "kind": "loan"})
    with pytest.raises(IntegrityError), engine.begin() as conn:
        conn.execute(text(_INSERT), {"id": "a2", "kind": "mortgage"})

    inspector = inspect(engine)
    columns = {c["name"] for c in inspector.get_columns("finance_loan_reports")}
    assert {"user_id", "source_record_id", "lender", "account_id", "status"} <= columns
    assert columns >= REPORT_FIGURES
    assert any(
        u["column_names"] == ["source_record_id"]
        for u in inspector.get_unique_constraints("finance_loan_reports")
    )

    command.downgrade(config, PARENT_REVISION)
    assert "finance_loan_reports" not in inspect(engine).get_table_names()
    with engine.begin() as conn:
        kind, archived = conn.execute(
            text("SELECT kind, is_archived FROM finance_accounts WHERE id = 'a1'")
        ).one()
    assert (kind, archived) == ("bank", 1)  # never money on hand after a downgrade


def test_model_matches_the_migration():
    model_columns = set(FinanceLoanReport.__table__.columns.keys())
    assert model_columns >= REPORT_FIGURES
    assert "loan" in ACCOUNT_KINDS


@pytest.mark.parametrize(
    ("shortfall", "dp_to_loan", "expected"),
    [
        (0, "132.40", False),
        (1, "132.40", True),  # any shortfall is short, whatever DP-to-loan says
        (0, "99.99", True),
        (0, "100", False),
        (0, "100.00", False),
        (None, None, False),  # no report yet
        (None, "98.5", True),
        (0, "n/a", False),  # unreadable figure is not a false alarm
        (-500, None, False),
    ],
)
def test_is_short(shortfall, dp_to_loan, expected):
    assert is_short(shortfall, dp_to_loan) is expected


def test_loan_shapes_default_to_unknown_before_a_report():
    empty = LoansResponse()
    assert empty.loans == [] and empty.total_outstanding_minor == 0
    loan = LoanResponse(account_id="a1", name="Bajaj LAS", outstanding_minor=50_000_00)
    assert set(LoanResponse.model_fields) >= REPORT_FIGURES
    assert all(getattr(loan, f) is None for f in REPORT_FIGURES - {"outstanding_minor"})
    assert loan.low_coverage is False
