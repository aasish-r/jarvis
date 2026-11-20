"""Loan account read side: the loans endpoint, its label, and Available untouched (#541)."""

from datetime import date, datetime

from app.domains.finance import loans, service
from app.domains.finance.capture.models import FinanceLoanReport, FinanceSourceRecord
from app.domains.finance.schemas import LoanResponse

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
AS_OF = date(2026, 10, 30)
OUTSTANDING = 46_000_000  # ₹4,60,000


async def _loan_account(db, user_id, *, balance=OUTSTANDING, archived=False):
    account = await service.create_account(
        db,
        user_id,
        {
            "name": "Bajaj LAS",
            "kind": "loan",
            "institution": "Bajaj Finance",
            "balance_minor": balance,
        },
    )
    account.is_archived = archived
    await db.flush()
    return account


async def _report(db, user_id, account, n, **figures):
    record = FinanceSourceRecord(
        user_id=user_id, source="gmail", external_message_id=f"loan-{n}", sender="x@bajaj"
    )
    db.add(record)
    await db.flush()
    fields = {
        "status": "ok",
        "lender": "Bajaj Finserv",
        "lender_name": "Bajaj Finance Limited",
        "loan_kind": "securities",
        "account_ref": "234760",
        "as_of": date(2026, 11, 18),
        "received_at": datetime(2026, 11, 18, 9, 0),
        "outstanding_minor": OUTSTANDING,
        "drawing_power_minor": 46_509_900,
        "dp_to_loan_percent": "101.98",
        "shortfall_minor": 0,
        "sanction_minor": 50_000_000,
        "pledged_value_minor": 90_000_000,
        "outstanding_interest_minor": 120_000,
        "outstanding_charges_minor": 5_900,
        "available_for_disbursement_minor": 509_900,
    }
    fields.update(figures)
    row = FinanceLoanReport(
        user_id=user_id, source_record_id=record.id, account_id=account.id, **fields
    )
    db.add(row)
    await db.flush()
    return row


async def test_no_loan_is_an_empty_list(db, sample_user):
    result = await loans.loans_response(db, sample_user.id)
    assert result.loans == []
    assert result.total_outstanding_minor == 0
    assert loans.loans_summary(result) == []


async def test_a_loan_without_a_report_has_only_its_balance(db, sample_user):
    await _loan_account(db, sample_user.id)
    (loan,) = (await loans.loans_response(db, sample_user.id)).loans
    assert loan.outstanding_minor == OUTSTANDING
    assert loan.drawing_power_minor is None
    assert loan.as_of is None
    assert loan.low_coverage is False


async def test_a_loan_with_a_report_returns_every_figure(db, sample_user):
    account = await _loan_account(db, sample_user.id)
    await _report(db, sample_user.id, account, 1)
    result = await loans.loans_response(db, sample_user.id)
    (loan,) = result.loans
    assert result.total_outstanding_minor == OUTSTANDING
    assert loan.account_id == account.id
    assert loan.institution == "Bajaj Finance"
    assert loan.account_ref == "234760"
    assert loan.sanction_minor == 50_000_000
    assert loan.outstanding_minor == OUTSTANDING
    assert loan.outstanding_interest_minor == 120_000
    assert loan.outstanding_charges_minor == 5_900
    assert loan.drawing_power_minor == 46_509_900
    assert loan.available_for_disbursement_minor == 509_900
    assert loan.shortfall_minor == 0
    assert loan.dp_to_loan_percent == "101.98"
    assert loan.pledged_value_minor == 90_000_000
    assert loan.lender_name == "Bajaj Finance Limited"
    assert loan.loan_kind == "securities"
    assert loan.emi_minor is None
    assert loan.next_due_on is None
    assert loan.interest_rate_percent is None
    assert loan.facts == []
    assert loan.as_of == date(2026, 11, 18)
    assert loan.low_coverage is False


async def test_a_term_loan_maps_its_emi_due_date_rate_and_facts(db, sample_user):
    account = await _loan_account(db, sample_user.id, balance=124_000_000)
    await _report(
        db,
        sample_user.id,
        account,
        1,
        lender="HDFC Bank",
        lender_name="HDFC Bank Ltd",
        loan_kind="home",
        outstanding_minor=124_000_000,
        drawing_power_minor=None,
        dp_to_loan_percent=None,
        shortfall_minor=None,
        pledged_value_minor=None,
        available_for_disbursement_minor=None,
        emi_minor=2_450_000,
        next_due_on=date(2026, 12, 5),
        interest_rate_percent="8.6",
        facts_json=[{"label": "Tenure left", "value": "212 months"}, {"label": 3}],
    )
    (loan,) = (await loans.loans_response(db, sample_user.id)).loans
    assert loan.loan_kind == "home"
    assert loan.emi_minor == 2_450_000
    assert loan.next_due_on == date(2026, 12, 5)
    assert loan.interest_rate_percent == "8.6"
    assert [(f.label, f.value) for f in loan.facts] == [("Tenure left", "212 months")]
    assert loan.pledged_value_minor is None
    assert loan.low_coverage is False


async def test_a_loan_from_any_lender_is_listed(db, sample_user):
    account = await _loan_account(db, sample_user.id)
    await _report(db, sample_user.id, account, 1, lender="Tata Capital", loan_kind="personal")
    (loan,) = (await loans.loans_response(db, sample_user.id)).loans
    assert loan.loan_kind == "personal"
    assert loan.drawing_power_minor == 46_509_900


async def test_the_newest_report_wins_and_only_ok_ones_count(db, sample_user):
    account = await _loan_account(db, sample_user.id)
    await _report(db, sample_user.id, account, 1, as_of=date(2026, 11, 10), drawing_power_minor=1)
    await _report(db, sample_user.id, account, 2, as_of=date(2026, 11, 18), drawing_power_minor=2)
    await _report(
        db,
        sample_user.id,
        account,
        3,
        as_of=date(2026, 11, 19),
        drawing_power_minor=3,
        status="failed",
    )
    # Same day: the later received_at wins.
    await _report(
        db,
        sample_user.id,
        account,
        4,
        as_of=date(2026, 11, 18),
        received_at=datetime(2026, 11, 18, 18, 0),
        drawing_power_minor=4,
    )
    (loan,) = (await loans.loans_response(db, sample_user.id)).loans
    assert loan.drawing_power_minor == 4


async def test_low_coverage_follows_the_reports_own_shortfall(db, sample_user):
    short = await _loan_account(db, sample_user.id)
    await _report(db, sample_user.id, short, 1, shortfall_minor=250_000, dp_to_loan_percent="96.00")
    (loan,) = (await loans.loans_response(db, sample_user.id)).loans
    assert loan.low_coverage is True


async def test_a_payment_after_the_report_clears_the_shortfall_it_stated(db, sample_user):
    # Report: outstanding 4,60,000 against drawing power 4,20,000 -> short by 40,000.
    account = await _loan_account(db, sample_user.id)
    await _report(
        db,
        sample_user.id,
        account,
        1,
        drawing_power_minor=42_000_000,
        shortfall_minor=4_000_000,
        dp_to_loan_percent="91.30",
    )
    (loan,) = (await loans.loans_response(db, sample_user.id)).loans
    assert loan.shortfall_minor == 4_000_000 and loan.low_coverage is True
    # A Rs 1,00,000 payment after the report lowers the balance to 3,60,000.
    await service.update_account(
        db,
        sample_user.id,
        account,
        {"balance_minor": OUTSTANDING - 10_000_000, "balance_as_of": account.balance_as_of},
        owner_edit=False,
    )
    (loan,) = (await loans.loans_response(db, sample_user.id)).loans
    assert loan.shortfall_minor == 0 and loan.low_coverage is False
    assert loan.dp_to_loan_percent == "91.30"  # the cover % stays as the report stated


async def test_archived_loans_are_left_out(db, sample_user):
    await _loan_account(db, sample_user.id, archived=True)
    assert (await loans.loans_response(db, sample_user.id)).loans == []


def test_label_for_a_loan_against_securities():
    loan = LoanResponse(
        account_id="a",
        name="Bajaj LAS",
        institution="Bajaj Finserv",
        loan_kind="securities",
        outstanding_minor=OUTSTANDING,
        drawing_power_minor=46_509_900,
        dp_to_loan_percent="101.98",
        shortfall_minor=0,
        as_of=date(2026, 11, 18),
    )
    assert loans.loan_label(loan) == (
        "₹4,60,000 owed to Bajaj Finserv (loan against securities) as of 18 Nov 2026"
        " · limit ₹4,65,099 · cover 101.98% · not short"
    )
    short = loan.model_copy(update={"shortfall_minor": 250_000, "low_coverage": True})
    assert loans.loan_label(short).endswith("· short by ₹2,500")
    bare = LoanResponse(account_id="a", name="Bajaj LAS", outstanding_minor=OUTSTANDING)
    assert loans.loan_label(bare) == "₹4,60,000 owed to Bajaj LAS"


def test_label_for_a_home_loan_states_only_its_own_figures():
    loan = LoanResponse(
        account_id="h",
        name="Home loan",
        institution="HDFC Bank",
        loan_kind="home",
        outstanding_minor=124_000_000,
        emi_minor=2_450_000,
        next_due_on=date(2026, 12, 5),
        interest_rate_percent="8.6",
    )
    label = loans.loan_label(loan)
    assert label == "₹12,40,000 owed to HDFC Bank (home loan) · EMI ₹24,500 due 5 Dec · 8.6%"
    for absent in ("limit", "cover", "short", "Bajaj", "drawing", "DP"):
        assert absent not in label
    other = loan.model_copy(
        update={"loan_kind": "other", "emi_minor": None, "interest_rate_percent": None}
    )
    assert loans.loan_label(other) == "₹12,40,000 owed to HDFC Bank · due 5 Dec"


async def test_available_and_month_spent_ignore_a_loan(db, sample_user, monkeypatch):
    async def fake_today(db, user_id):
        return AS_OF

    monkeypatch.setattr(service, "today", fake_today)
    user_id = sample_user.id
    await service.create_account(
        db, user_id, {"name": "HDFC", "kind": "bank", "balance_minor": 1_000_000}
    )
    await service.create_transaction(
        db,
        user_id,
        {
            "occurred_on": date(2026, 10, 5),
            "amount_minor": 100_000,
            "my_share_minor": 100_000,
            "direction": "expense",
            "merchant": "HP Petrol",
        },
    )
    before = await service.get_overview(db, user_id, as_of=AS_OF)
    account = await _loan_account(db, user_id)
    # Paying the loan is a transfer, never Spent.
    await service.create_transaction(
        db,
        user_id,
        {
            "occurred_on": date(2026, 10, 6),
            "amount_minor": 500_000,
            "my_share_minor": 500_000,
            "direction": "transfer",
            "merchant": "Bajaj Finance",
            "account_id": account.id,
        },
    )
    after = await service.get_overview(db, user_id, as_of=AS_OF)
    assert after.available_minor == before.available_minor
    assert after.month == before.month
    assert after.components == before.components


async def _auth(client, email):
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "name": "L"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def test_loans_endpoint_is_owner_scoped(db, client):
    headers, user_id = await _auth(client, "loans@example.com")
    other_headers, _ = await _auth(client, "other@example.com")
    created = await client.post(
        "/api/finance/accounts",
        headers=headers,
        json={"name": "Bajaj LAS", "kind": "loan", "balance_minor": OUTSTANDING},
    )
    assert created.status_code == 200, created.text
    account = await service.get_account(db, user_id, created.json()["id"])
    await _report(db, user_id, account, 1)

    mine = (await client.get("/api/finance/loans", headers=headers)).json()
    assert mine["total_outstanding_minor"] == OUTSTANDING
    assert mine["loans"][0]["drawing_power_minor"] == 46_509_900
    theirs = (await client.get("/api/finance/loans", headers=other_headers)).json()
    assert theirs == {"loans": [], "total_outstanding_minor": 0}
    assert (await client.get("/api/finance/loans")).status_code in (401, 403)
