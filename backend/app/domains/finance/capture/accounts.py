"""Accounts from verified alerts: discovery by institution + last-4, and balances (#354).

A verified alert names an institution (taken from its DKIM domain, never from
the model) and the last-4 digits code found in the body. That pair finds the
owner's account, or creates a ``discovered`` one named after the bank ("HDFC
Bank", "HDFC Bank Credit Card") with the digits stored separately. When the
bank's own alert says the digits are the owner's (``Assessment.account_owned``)
the account is confirmed at once (:func:`confirm_owned`); otherwise rows on it
wait for the owner's one answer to "Is HDFC Bank ••2210 yours?"
(``finance_service.account_review_question``) before anything posts.

Institution names are compared on a normalised key, so an account the owner
created as "HDFC" matches alerts from "HDFC Bank". An account the owner archived
("not mine / not used") is never re-created.

A wallet that signs its own mail (Amazon Pay, ``trust.wallet_signer``) is one account
named after it ("Amazon Pay"), found by that exact institution only: never a FASTag,
never an unnamed wallet the owner made (#544).
"""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.finance import service as finance_service
from app.domains.finance.capture import fastag
from app.domains.finance.capture.trust import WALLET_INSTITUTIONS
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
    if kind == "wallet" and institution in WALLET_INSTITUTIONS:
        return institution  # "Amazon Pay"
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


async def _issuer_wallets(db: AsyncSession, user_id: str, institution: str) -> list[FinanceAccount]:
    result = await db.execute(
        select(FinanceAccount)
        .where(FinanceAccount.user_id == user_id, FinanceAccount.kind == "wallet")
        .order_by(FinanceAccount.created_at)
    )
    return [row for row in result.scalars().all() if same_institution(row.institution, institution)]


async def _all_wallets(db: AsyncSession, user_id: str) -> list[FinanceAccount]:
    result = await db.execute(
        select(FinanceAccount)
        .where(FinanceAccount.user_id == user_id, FinanceAccount.kind == "wallet")
        .order_by(FinanceAccount.created_at)
    )
    return list(result.scalars().all())


async def find_account(
    db: AsyncSession,
    user_id: str,
    *,
    institution: str,
    last4: str | None,
    kind: str,
    vehicle: str | None = None,
) -> tuple[FinanceAccount | None, bool]:
    """``(account, archived_match)``: a live account, or whether one was archived.

    A toll that names no vehicle (``last4`` None) is on the issuer's tag: the
    "ICICI FASTag" wallet, else the owner's only wallet from that issuer.
    """
    if kind == "wallet" and institution in WALLET_INSTITUTIONS:
        wallets = await _issuer_wallets(db, user_id, institution)
        rows = [row for row in wallets if at_institution(row, institution)]
        if not any(not row.is_archived for row in rows):
            # A wallet the owner made by hand ("Amazon Pay", no institution) is the
            # same wallet: never discover a second one beside it.
            rows += [
                row
                for row in await _all_wallets(db, user_id)
                if not row.institution and institution_key(row.name) == institution_key(institution)
            ]
        live = next((row for row in rows if not row.is_archived), None)
        return live, live is None and bool(rows)
    if kind == "wallet" and last4 is None:
        wallets = await _issuer_wallets(db, user_id, institution)
        keyed = [row for row in wallets if row.last4 is None]
        rows = keyed or (wallets if len(wallets) == 1 else [])
        live = next((row for row in rows if not row.is_archived), None)
        return live, live is None and bool(rows)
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


def at_institution(row: FinanceAccount, institution: str | None) -> bool:
    """The account names this very institution (never an unnamed one, never a prefix)."""
    key = institution_key(row.institution)
    return bool(key) and key == institution_key(institution)


async def sole_account(
    db: AsyncSession, user_id: str, *, institution: str, kind: str, tail: str | None = None
) -> FinanceAccount | None:
    """The owner's one confirmed, live account of ``kind`` at ``institution``, else ``None``.

    With a masked ``tail`` ("Account XX947") only accounts whose last-4 ends with it
    count, so a tail no account at that bank has is a different account: ``None``.

    For an alert from the bank that shows no digits: with exactly one such
    account there is nothing to ask; with none or several, the owner is asked. The
    bank must match exactly ("SBI" is not "SBI Card"), an account without an
    institution never counts, and an unconfirmed one at that bank makes it ambiguous.
    """
    result = await db.execute(
        select(FinanceAccount)
        .where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.kind == kind,
            FinanceAccount.is_archived.is_(False),
        )
        .order_by(FinanceAccount.created_at, FinanceAccount.id)
    )
    rows = [row for row in result.scalars().all() if at_institution(row, institution)]
    if tail:
        rows = [row for row in rows if (row.last4 or "").endswith(tail)]
    return rows[0] if len(rows) == 1 and not rows[0].discovered else None


async def conflicts(db: AsyncSession, user_id: str, account: FinanceAccount) -> bool:
    """Another of the owner's accounts has these digits as a different kind or bank.

    Then the digits could belong to either, so the owner is asked; a FASTag's
    digits are a vehicle's, never compared with a bank's.
    """
    if account.kind == "wallet" or not account.last4:
        return False
    result = await db.execute(
        select(FinanceAccount).where(
            FinanceAccount.user_id == user_id,
            FinanceAccount.last4 == account.last4,
            FinanceAccount.id != account.id,
            FinanceAccount.kind != "wallet",
        )
    )
    return any(
        other.kind != account.kind or not same_institution(other.institution, account.institution)
        for other in result.scalars().all()
    )


async def discover_account(
    db: AsyncSession,
    user_id: str,
    *,
    institution: str,
    last4: str | None,
    kind: str,
    vehicle: str | None = None,
) -> FinanceAccount | None:
    """The owner's account for institution + last-4, created ``discovered`` if new.

    ``None`` when the owner archived that account: the row then stages without one.
    The caller confirms it when the alert proves it is the owner's (``confirm_owned``).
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


async def confirm_owned(db: AsyncSession, user_id: str, account: FinanceAccount) -> bool:
    """Confirm a discovered account the bank's own alert proved is the owner's.

    The same path as the owner's "Yes, mine": every row that waited only on the
    account posts. Not when another account has these digits as a different kind
    or bank (the owner is asked then). ``True`` when it confirmed.
    """
    if not account.discovered or account.is_archived or await conflicts(db, user_id, account):
        return False
    await finance_service._confirm_account(db, user_id, account)
    return True


async def update_balance(
    db: AsyncSession,
    user_id: str,
    account: FinanceAccount,
    balance_minor: int,
    stated_at: datetime | None,
) -> None:
    """A proven available balance updates a bank account or a wallet unless a newer
    one exists.

    A wallet's ``stated_at`` is when the issuer's alert arrived, the moment the
    wallet read compares its rows by (``wallets.counts_after``). Never a card or a
    loan: a loan's balance is the amount owed, set by the lender's report, never by
    an alert's available balance.
    """
    if account.kind not in ("bank", "wallet") or stated_at is None:
        return
    if account.balance_as_of is not None and account.balance_as_of >= stated_at:
        return  # an older line (a late mail, a backfill) never regresses it
    await finance_service.update_account(
        db,
        user_id,
        account,
        {"balance_minor": balance_minor, "balance_as_of": stated_at},
        owner_edit=False,
    )
