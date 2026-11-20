"""The Money questions waiting on the owner, as one derived read.

A row the code cannot settle is ``needs_review`` with a ``review_question``.
Rows on a newly discovered account that wait only on "Is HDFC Bank ••2210
yours?" are one question for the account, not one per row. Rows that ask what a
payee *is* ("₹X from V KAMESWARA RAO — spending, family or money moved?",
"Paying your Utkarsh card?") are one question per payee: an answer on one of
them is an answer for the payee (``for_payee``), so the siblings ride along.
Every other waiting row is its own question. This module derives that list
from the ledger (no stored state), so every consumer — the bell items, the
Conversation's Money review, the Assistant's "what's next" — agrees on what is
still open and a question disappears the moment its rows are answered, deleted, paired away or
its account is archived, by whatever path.

Order: account questions first (oldest account first: each one unblocks every
row waiting on it), then row questions newest first (the Money feed's order; a
payee group sits where its newest row would).

A payee group is the waiting rows with the same payee key
(``service.payee_key_of``) on the same side of the money flow whose question is
a type question: two or more answers, each one only reclassifying the row (its
type, Head, tags or title — what a payee rule learns). A question whose answer
is about that one payment (a duplicate, the amount, which account, did it go
through) never groups, and a row the owner edited keeps its own question (a
payee rule never claims it).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.finance.service import RULE_FIELDS, account_review_question, payee_key_of

QuestionKind = Literal["account", "row"]

# What a payee-wide answer may change: a payee rule's fields ("head" is a Head
# named instead of picked). An option touching anything else is about the row.
_PAYEE_PATCH_FIELDS = frozenset({*RULE_FIELDS, "head"})


@dataclass(frozen=True)
class OpenQuestion:
    """One question waiting on the owner.

    ``ref_id`` is the identity the question is keyed on (the account for an
    account question, the row otherwise — for a payee group its oldest row, so
    the key holds while newer rows join); ``transaction_id`` is the row the
    review shows — for an account question or a payee group, its newest waiting
    row. ``member_ids`` are a row question's rows, newest first (one for a lone
    question); ``waiting_count`` counts the rows an answer settles.
    """

    kind: QuestionKind
    ref_id: str
    transaction_id: str
    account_id: str | None
    question: str | None
    waiting_count: int
    amount_minor: int
    occurred_on: date
    member_ids: tuple[str, ...] = ()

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
                FinanceTransaction.review_options,
                FinanceTransaction.counterparty,
                FinanceTransaction.merchant,
                FinanceTransaction.direction,
                FinanceTransaction.flow,
                FinanceTransaction.user_edited,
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
    # Row questions in review order; a payee group is one entry (its rows,
    # newest first) at its newest row's place.
    row_groups: list[list] = []
    by_payee: dict[tuple[str, bool], list] = {}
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
        key = payee_group_key(row)
        if key is not None and key in by_payee:
            by_payee[key].append(row)
            continue
        group = [row]
        if key is not None:
            by_payee[key] = group
        row_groups.append(group)
    row_questions = [
        OpenQuestion(
            kind="row",
            ref_id=group[-1].id,
            transaction_id=group[0].id,
            account_id=group[0].account_id,
            question=group[0].review_question,
            waiting_count=len(group),
            amount_minor=group[0].amount_minor,
            occurred_on=group[0].occurred_on,
            member_ids=tuple(row.id for row in group),
        )
        for group in row_groups
    ]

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


def incoming_side(row) -> bool:
    """Whether ``row``'s money came in (income, refund, or family received)."""
    return row.direction in ("income", "refund") or (row.direction == "family" and row.flow == "in")


def payee_group_key(row) -> tuple[str, bool] | None:
    """``(payee key, incoming)`` when ``row``'s question is one answer per payee, else None.

    The one definition of a payee (type) question: the queue groups by it, an
    answer to one teaches the payee by default, and a rule application answers
    the payee's other waiting rows that share it.
    """
    if row.user_edited:
        return None
    options = list(row.review_options or [])
    if len(options) < 2:
        return None
    for option in options:
        patch = option.get("patch") or {}
        if not patch or not set(patch) <= _PAYEE_PATCH_FIELDS:
            return None
    key = payee_key_of(row.counterparty, row.merchant)
    if key is None:
        return None
    return key, incoming_side(row)


async def question_for_transaction(
    db: AsyncSession, user_id: str, transaction_id: str
) -> OpenQuestion | None:
    """The open question a row is part of (its own, its payee's or its account's), if any.

    Any row waiting on an account question or in a payee group opens that
    question, so the Money feed can open the review from whichever waiting row
    the owner tapped.
    """
    questions = await open_questions(db, user_id)
    for question in questions:
        if question.kind == "row" and transaction_id in question.member_ids:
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


__all__ = [
    "OpenQuestion",
    "QuestionKind",
    "incoming_side",
    "open_questions",
    "payee_group_key",
    "question_for_transaction",
]
