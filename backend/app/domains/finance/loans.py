"""Loans: what the owner owes, read from the lender's valuation reports (#541).

A ``loan`` account is a liability that never counts in Available (that sums only
bank and credit-card accounts), never in Spent, and never as money on hand. Its
balance is the outstanding amount; every other figure (sanction, drawing power,
DP to Loan, pledged value ...) is the newest ``ok`` report's own, ``None`` before
any. Newest is by ``(as_of, received_at)``, the way ``holdings._age`` orders CAS
statements. A payment to a loan is a ``transfer``, never spending.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.capture.models import FinanceLoanReport
from app.domains.finance.holdings import _age
from app.domains.finance.models import FinanceAccount
from app.domains.finance.money import format_inr
from app.domains.finance.schemas import LoanResponse, LoansResponse, is_short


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


def _loan(account: FinanceAccount, report: FinanceLoanReport | None) -> LoanResponse:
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
        shortfall_minor=report.shortfall_minor if report else None,
        dp_to_loan_percent=report.dp_to_loan_percent if report else None,
        pledged_value_minor=report.pledged_value_minor if report else None,
        as_of=report.as_of if report else None,
        low_coverage=bool(report) and is_short(report.shortfall_minor, report.dp_to_loan_percent),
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
    """One line for the Assistant, e.g. "₹4,60,000 owed to Bajaj Finance as of 18 Nov 2026 ·
    drawing power ₹4,65,099 · DP to Loan 101.98% · no shortfall"."""
    owed = f"{format_inr(loan.outstanding_minor)} owed to {loan.institution or loan.name}"
    if loan.as_of:
        owed += f" as of {_day(loan.as_of)}"
    parts = [owed]
    if loan.drawing_power_minor is not None:
        parts.append(f"drawing power {format_inr(loan.drawing_power_minor)}")
    if loan.dp_to_loan_percent is not None:
        parts.append(f"DP to Loan {loan.dp_to_loan_percent}%")
    if loan.shortfall_minor is not None and loan.shortfall_minor > 0:
        parts.append(f"shortfall {format_inr(loan.shortfall_minor)}")
    elif loan.low_coverage:
        parts.append("below 100% cover")
    elif loan.as_of is not None:
        parts.append("no shortfall")
    return " · ".join(parts)


def loans_summary(loans: LoansResponse) -> list[str]:
    """The Assistant's lines for ``finance.summary``: one per loan, none when no loan."""
    return [loan_label(loan) for loan in loans.loans]
