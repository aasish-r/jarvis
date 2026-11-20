"""Loans: what the owner owes, read from the lender's valuation reports (#541).

Any lender's loan fits: home, vehicle, personal, a loan against securities. A
``loan`` account is a liability that never counts in Available (that sums only
bank and credit-card accounts), never in Spent, and never as money on hand. Its
balance is the outstanding amount; every other figure (limit, cover, collateral,
EMI, rate ...) is the newest ``ok`` report's own, ``None`` before any or when the
report does not state it. Newest is by ``(as_of, received_at)``, the way
``holdings._age`` orders CAS statements. A payment to a loan is a ``transfer``, never spending.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.capture.models import FinanceLoanReport
from app.domains.finance.holdings import _age
from app.domains.finance.models import FinanceAccount
from app.domains.finance.money import format_inr
from app.domains.finance.schemas import LoanFact, LoanResponse, LoansResponse, is_short

KIND_LABELS: dict[str, str] = {
    "securities": "loan against securities",
    "home": "home loan",
    "personal": "personal loan",
    "vehicle": "vehicle loan",
    "education": "education loan",
    "gold": "gold loan",
    "business": "business loan",
    "credit_line": "credit line",
}
"""Words for each ``loan_kind``; ``other`` and unknown kinds get none."""


async def _newest_reports(
    db: AsyncSession, user_id: str, account_ids: list[str]
) -> dict[str, FinanceLoanReport]:
    if not account_ids:
        return {}
    rows = (
        (
            await db.execute(
                select(FinanceLoanReport).where(
                    FinanceLoanReport.user_id == user_id,
                    FinanceLoanReport.status == "ok",
                    FinanceLoanReport.account_id.in_(account_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    newest: dict[str, FinanceLoanReport] = {}
    for row in rows:
        current = newest.get(row.account_id or "")
        if current is None or _age(row.as_of, row.received_at) > _age(
            current.as_of, current.received_at
        ):
            newest[row.account_id or ""] = row
    return newest


def _facts(raw: object) -> list[LoanFact]:
    if not isinstance(raw, list):
        return []
    return [
        LoanFact(label=item["label"], value=item["value"])
        for item in raw
        if isinstance(item, dict)
        and isinstance(item.get("label"), str)
        and isinstance(item.get("value"), str)
    ]


def _shortfall(account: FinanceAccount, report: FinanceLoanReport | None) -> int | None:
    """The report's shortfall, recomputed from the drawing power when payments made after
    the report lowered the balance below the outstanding it stated."""
    if report is None:
        return None
    if (
        report.drawing_power_minor is not None
        and report.shortfall_minor is not None
        and account.balance_minor < report.outstanding_minor
    ):
        return max(0, account.balance_minor - report.drawing_power_minor)
    return report.shortfall_minor


def _loan(account: FinanceAccount, report: FinanceLoanReport | None) -> LoanResponse:
    shortfall = _shortfall(account, report)
    # The stated cover % is stale once payments moved the balance: only the shortfall counts.
    stale = report is not None and shortfall != report.shortfall_minor
    return LoanResponse(
        account_id=account.id,
        name=account.name,
        institution=account.institution,
        account_ref=report.account_ref if report else None,
        sanction_minor=report.sanction_minor if report else None,
        outstanding_minor=account.balance_minor,
        outstanding_interest_minor=report.outstanding_interest_minor if report else None,
        outstanding_charges_minor=report.outstanding_charges_minor if report else None,
        drawing_power_minor=report.drawing_power_minor if report else None,
        available_for_disbursement_minor=(
            report.available_for_disbursement_minor if report else None
        ),
        shortfall_minor=shortfall,
        dp_to_loan_percent=report.dp_to_loan_percent if report else None,
        pledged_value_minor=report.pledged_value_minor if report else None,
        lender_name=report.lender_name if report else None,
        loan_kind=report.loan_kind if report else None,
        emi_minor=report.emi_minor if report else None,
        next_due_on=report.next_due_on if report else None,
        interest_rate_percent=report.interest_rate_percent if report else None,
        facts=_facts(report.facts_json) if report else [],
        as_of=report.as_of if report else None,
        low_coverage=bool(report)
        and is_short(shortfall, None if stale else report.dp_to_loan_percent),
    )


async def loans_response(db: AsyncSession, user_id: str) -> LoansResponse:
    """One entry per open loan account, oldest account first."""
    accounts = (
        (
            await db.execute(
                select(FinanceAccount)
                .where(
                    FinanceAccount.user_id == user_id,
                    FinanceAccount.kind == "loan",
                    FinanceAccount.is_archived.is_(False),
                )
                .order_by(FinanceAccount.created_at, FinanceAccount.id)
            )
        )
        .scalars()
        .all()
    )
    reports = await _newest_reports(db, user_id, [a.id for a in accounts])
    loans = [_loan(account, reports.get(account.id)) for account in accounts]
    return LoansResponse(
        loans=loans, total_outstanding_minor=sum(loan.outstanding_minor for loan in loans)
    )


def _day(value: date) -> str:
    return f"{value.day} {value:%b %Y}"


def loan_label(loan: LoanResponse) -> str:
    """One line for the Assistant with only the figures the lender stated, e.g.
    "₹4,60,000 owed to Bajaj Finserv (loan against securities) as of 18 Nov 2026 ·
    limit ₹4,65,099 · cover 101.98% · not short", or for a term loan
    "₹12,40,000 owed to HDFC Bank (home loan) · EMI ₹24,500 due 5 Dec · 8.6%"."""
    owed = f"{format_inr(loan.outstanding_minor)} owed to {loan.institution or loan.name}"
    kind = KIND_LABELS.get(loan.loan_kind or "")
    if kind:
        owed += f" ({kind})"
    if loan.as_of:
        owed += f" as of {_day(loan.as_of)}"
    parts = [owed]
    if loan.drawing_power_minor is not None:
        parts.append(f"limit {format_inr(loan.drawing_power_minor)}")
    if loan.dp_to_loan_percent is not None:
        parts.append(f"cover {loan.dp_to_loan_percent}%")
    if loan.shortfall_minor is not None and loan.shortfall_minor > 0:
        parts.append(f"short by {format_inr(loan.shortfall_minor)}")
    elif loan.low_coverage:
        parts.append("cover below 100%")
    elif loan.shortfall_minor is not None or loan.dp_to_loan_percent is not None:
        parts.append("not short")
    due = f"due {loan.next_due_on.day} {loan.next_due_on:%b}" if loan.next_due_on else None
    if loan.emi_minor is not None:
        parts.append(" ".join(filter(None, [f"EMI {format_inr(loan.emi_minor)}", due])))
    elif due:
        parts.append(due)
    if loan.interest_rate_percent is not None:
        parts.append(f"{loan.interest_rate_percent}%")
    return " · ".join(parts)


def loans_summary(loans: LoansResponse) -> list[str]:
    """The Assistant's lines for ``finance.summary``: one per loan, none when no loan."""
    return [loan_label(loan) for loan in loans.loans]
