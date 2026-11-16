"""The Money questions waiting on the owner, as one derived read.

A row the code cannot settle is ``needs_review`` with a ``review_question``.
Rows on a newly discovered account that wait only on "Is HDFC Bank ••2210
yours?" are one question for the account, not one per row; every other waiting
row is its own question. This module derives that list from the ledger (no
stored state), so every consumer — the bell items, the Conversation's Money
review, the Assistant's "what's next" — agrees on what is still open and a
question disappears the moment its rows are answered, deleted, paired away or
its account is archived, by whatever path.

Order: account questions first (oldest account first: each one unblocks every
row waiting on it), then row questions newest first (the Money feed's order).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.service import account_review_question

QuestionKind = Literal["account", "row"]


@dataclass(frozen=True)
class OpenQuestion:
    """One question waiting on the owner.

    ``ref_id`` is the identity the question is keyed on (the account for an
    account question, the row otherwise); ``transaction_id`` is the row the
    review shows — for an account question, its newest waiting row.
    """

    kind: QuestionKind
    ref_id: str
    transaction_id: str
    account_id: str | None
    question: str | None
    waiting_count: int
    amount_minor: int
    occurred_on: date

    @property
    def key(self) -> tuple[str, str]:
        return (self.kind, self.ref_id)


async def open_questions(db: AsyncSession, user_id: str) -> list[OpenQuestion]:
    """Every open Money question for the owner, in review order."""
    # Plain columns, not entities: a backfill can leave hundreds of rows waiting
    # and this runs on every reconcile.
    rows = (
        await db.execute(
            select(
                FinanceTransaction.id,
                FinanceTransaction.account_id,
                FinanceTransaction.review_question,
                FinanceTransaction.amount_minor,
                FinanceTransaction.occurred_on,
            )
            .where(
                FinanceTransaction.user_id == user_id,
                FinanceTransaction.status == "needs_review",
                FinanceTransaction.deleted_at.is_(None),
            )
            .order_by(
                FinanceTransaction.occurred_on.desc(),
                FinanceTransaction.created_at.desc(),
                FinanceTransaction.id.desc(),
            )
        )
    ).all()
    if not rows:
        return []
    account_ids = {row.account_id for row in rows if row.account_id}
    accounts: dict[str, FinanceAccount] = {}
    if account_ids:
        result = await db.execute(
            select(FinanceAccount).where(
                FinanceAccount.user_id == user_id, FinanceAccount.id.in_(account_ids)
            )
        )
        accounts = {account.id: account for account in result.scalars().all()}

    account_questions_text = {
        account_id: account_review_question(account) for account_id, account in accounts.items()
    }
    waiting: dict[str, list] = {}
    row_questions: list[OpenQuestion] = []
    for row in rows:
        account = accounts.get(row.account_id) if row.account_id else None
        if (
            account is not None
            and account.discovered
            and row.review_question == account_questions_text[account.id]
        ):
            if account.is_archived:
                # The owner archived the account: its question is gone even
                # though the rows that asked it have not been answered.
                continue
            waiting.setdefault(account.id, []).append(row)
            continue
        row_questions.append(
            OpenQuestion(
                kind="row",
                ref_id=row.id,
                transaction_id=row.id,
                account_id=row.account_id,
                question=row.review_question,
                waiting_count=1,
                amount_minor=row.amount_minor,
                occurred_on=row.occurred_on,
            )
        )

    account_questions = []
    ordered_accounts = sorted(
        (accounts[account_id] for account_id in waiting),
        key=lambda account: (account.created_at is None, account.created_at, account.id),
    )
    for account in ordered_accounts:
        newest = waiting[account.id][0]
        account_questions.append(
            OpenQuestion(
                kind="account",
                ref_id=account.id,
                transaction_id=newest.id,
                account_id=account.id,
                question=account_review_question(account),
                waiting_count=len(waiting[account.id]),
                amount_minor=newest.amount_minor,
                occurred_on=newest.occurred_on,
            )
        )
    return account_questions + row_questions


async def question_for_transaction(
    db: AsyncSession, user_id: str, transaction_id: str
) -> OpenQuestion | None:
    """The open question a row is part of (its own, or its account's), if any.

    Any row waiting on an account question opens that account's question, so the
    Money feed can open the review from whichever waiting row the owner tapped.
    """
    questions = await open_questions(db, user_id)
    for question in questions:
        if question.kind == "row" and question.ref_id == transaction_id:
            return question
    row = (
        await db.execute(
            select(FinanceTransaction).where(
                FinanceTransaction.user_id == user_id,
                FinanceTransaction.id == transaction_id,
                FinanceTransaction.status == "needs_review",
                FinanceTransaction.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if row is None or row.account_id is None:
        return None
    for question in questions:
        if (
            question.kind == "account"
            and question.ref_id == row.account_id
            and row.review_question == question.question
        ):
            return question
    return None


__all__ = ["OpenQuestion", "QuestionKind", "open_questions", "question_for_transaction"]
