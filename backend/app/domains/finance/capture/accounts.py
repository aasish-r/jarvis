"""Accounts from verified alerts: discovery by institution + last-4, and balances (#354).

A verified alert names an institution (taken from its DKIM domain, never from
the model) and the last-4 digits code found in the body. That pair finds the
owner's account, or creates a ``discovered`` one named after the bank ("HDFC
Bank", "HDFC Bank Credit Card") with the digits stored separately. Rows on a
discovered account wait for the owner's one answer to "Is HDFC Bank ••2210
yours?" (``finance_service.account_review_question``) before anything posts.

Institution names are compared on a normalised key, so an account the owner
created as "HDFC" matches alerts from "HDFC Bank". An account the owner archived
("not mine / not used") is never re-created.
"""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance import service as finance_service
from app.domains.finance.capture import fastag
from app.domains.finance.models import FinanceAccount

_NOISE_WORDS = frozenset(
    {"bank", "ltd", "limited", "the", "of", "india", "co", "corporation", "small", "finance"}
)


def institution_key(name: str | None) -> str:
    tokens = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).split()
    return " ".join(token for token in tokens if token not in _NOISE_WORDS)


def same_institution(left: str | None, right: str | None) -> bool:
    a, b = institution_key(left), institution_key(right)
    if not a or not b:
        return True  # an account without an institution matches on digits alone
    return a == b or a.startswith(b + " ") or b.startswith(a + " ")


def account_name(institution: str, kind: str, *, vehicle: str | None = None) -> str:
    if kind == "wallet":  # "ICICI FASTag TG08BG5569": two cars may end alike
        return (
            f"{fastag.wallet_name(institution)} {vehicle}"
            if vehicle
            else fastag.wallet_name(institution)
        )
    return f"{institution} Credit Card" if kind == "credit_card" else institution


def _same_vehicle(rows: list[FinanceAccount], vehicle: str) -> list[FinanceAccount]:
    """Wallets for this vehicle: one that names it, else one that names no vehicle
    (owner-made or older); a wallet naming another car never matches."""

    def plates(row: FinanceAccount) -> set[str]:
        return fastag.vehicles_in(row.name or "")

    named = [row for row in rows if vehicle in plates(row)]
    return named or [row for row in rows if not plates(row)]


async def find_account(
    db: AsyncSession,
    user_id: str,
    *,
    institution: str,
    last4: str,
    kind: str,
    vehicle: str | None = None,
) -> tuple[FinanceAccount | None, bool]:
    """``(account, archived_match)``: a live account, or whether one was archived."""
    result = await db.execute(
        select(FinanceAccount)
        .where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.last4 == last4,
            FinanceAccount.kind == kind,
        )
        .order_by(FinanceAccount.created_at)
    )
    rows = [row for row in result.scalars().all() if same_institution(row.institution, institution)]
    if kind == "wallet" and vehicle:
        rows = _same_vehicle(rows, vehicle)
    live = next((row for row in rows if not row.is_archived), None)
    return live, live is None and bool(rows)


async def discover_account(
    db: AsyncSession,
    user_id: str,
    *,
    institution: str,
    last4: str,
    kind: str,
    vehicle: str | None = None,
) -> FinanceAccount | None:
    """The owner's account for institution + last-4, created ``discovered`` if new.

    ``None`` when the owner archived that account: the row then stages without one.
    """
    account, archived = await find_account(
        db, user_id, institution=institution, last4=last4, kind=kind, vehicle=vehicle
    )
    if account is not None or archived:
        return account
    return await finance_service.create_account(
        db,
        user_id,
        {
            "name": account_name(institution, kind, vehicle=vehicle),
            "kind": kind,
            "institution": institution,
            "last4": last4,
            "discovered": True,
        },
    )


async def update_balance(
    db: AsyncSession,
    user_id: str,
    account: FinanceAccount,
    balance_minor: int,
    stated_at: datetime | None,
) -> None:
    """A proven available balance updates a bank account unless a newer one exists."""
    if account.kind != "bank" or stated_at is None:
        return
    if account.balance_as_of is not None and account.balance_as_of >= stated_at:
        return  # the backfill reads newest first; an older line never regresses it
    await finance_service.update_account(
        db,
        user_id,
        account,
        {"balance_minor": balance_minor, "balance_as_of": stated_at},
        owner_edit=False,
    )
