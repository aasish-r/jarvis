"""A bank's own balance notice moves the account's balance (no model call).

Banks mail a daily "The available balance in your account ending XX9556 is Rs. INR
1,06,621.62 as of 03-DEC-26." notice. It is not a transaction, so the model calls it
``other`` and nothing books; before this reader it was thrown away and a bank
account's balance stayed whatever the last transaction alert that printed "Avl Bal"
said (months stale for HDFC, whose UPI alerts print none).

Code reads it, never the model: :func:`read` matches the one sentence that states
the account's last four digits, the balance and its date. Triage settles the mail
(``processor.apply_triage``), and :func:`apply` sets the balance of the owner's
**confirmed, live bank account** with those digits at the signing bank, as of the
end of the stated owner-local day, unless a newer stated balance exists
(``accounts.update_balance``). It never creates or confirms an account and never
touches a ledger row.

Salary (#558): HDFC sends no mail for the salary credit; it shows only as a jump in
this notice. When a notice moves an account, the rise no booked row explains is
``new balance − (previous stated balance + net posted movements on the account
dated after the previous stated day through this notice's day)``. When that rise is
at least ``SALARY_MIN_MINOR`` and the notice's day is within ``SALARY_WINDOW_DAYS``
of the owner's payday (either side, month boundaries included), it is the salary:
``salary.record(..., stated=False)``, which decides precedence over a stated salary.
The previous balance is the account's **previous balance notice** (the latest one
dated before this one, at most a week older), found among the stored notices, never
the account's current balance: notices are end-of-day figures, so the day boundary
is exact. Whichever notice of a pair is applied second measures the pair (it looks
both ways), so the answer does not depend on the order mails are processed in. A
transfer on the account counts in its evidence's direction (a credit leg is money
in).

Mail read before this reader existed, and notices read before salary learning, are
re-read once (:func:`backfill_once`, watermark ``v2``); the newest balance still
wins.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from datetime import time as dt_time

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import user_tz
from app.domains.finance import salary, service, wallets, windows
from app.domains.finance.capture import accounts, pipeline
from app.domains.finance.capture.crypto import decrypt_body
from app.domains.finance.capture.models import FinanceImportCursor, FinanceSourceRecord
from app.domains.finance.capture.trust import institution_for_domain, sender_class
from app.domains.finance.models import FinanceAccount, FinanceTransaction

logger = logging.getLogger(__name__)

KIND = "balance_notice"
BACKFILL_SOURCE = "balance-notices"
BACKFILL_VERSION = "v2"
# A rise nothing booked explains is the salary when it is at least this much...
SALARY_MIN_MINOR = 2_000_000
# ...and the notice's day is within this many days of payday.
SALARY_WINDOW_DAYS = salary.PAYDAY_WINDOW_DAYS
# A notice dated more than this before the mail arrived is not today's balance.
_MAX_AGE = timedelta(days=7)

_MONTHS = {
    name: number
    for number, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
        start=1,
    )
}

_AMOUNT = r"(?:(?:rs\.?|inr|₹)\s*){1,2}(?P<amount>\d[\d,]*(?:\.\d{1,2})?)(?P<dr>\s*dr\b)?"
_DATE = r"(?P<day>\d{1,2})[-/ ](?P<month>[a-z]{3}|\d{1,2})[-/ ](?P<year>\d{4}|\d{2})\b"
_LAST4 = r"[xX*.\s]*(?P<last4>\d{4})"
# The wordings HDFC has used, newest first:
#   "The available balance in your account ending XX9556 is Rs. INR 1,06,621.62 as of 03-DEC-26"
#   ("was" in 2025), and
#   "As of yesterday, 03-SEP-25 available balance is INR 24,858.40 in your A/c XX9556".
_NOTICE_RES = (
    re.compile(
        r"available\s+balance\s+(?:in|of|for)\s+your\s+(?:savings\s+|current\s+)?"
        r"(?:account|a/?c)\s*(?:no\.?\s*)?(?:ending(?:\s+with)?|number)?\s*[:\-]?\s*"
        + _LAST4
        + r"\s+(?:is|was)\s+"
        + _AMOUNT
        + r"\s+as\s+(?:of|on)\s+"
        + _DATE,
        re.IGNORECASE,
    ),
    re.compile(
        r"as\s+(?:of|on)\s+(?:yesterday,?\s+)?"
        + _DATE
        + r",?\s+(?:your\s+)?available\s+balance\s+(?:is|was)\s+"
        + _AMOUNT
        + r"\s+in\s+your\s+(?:savings\s+|current\s+)?(?:account|a/?c)\s*(?:no\.?\s*)?"
        + r"(?:ending(?:\s+with)?)?\s*"
        + _LAST4,
        re.IGNORECASE,
    ),
)


@dataclass(frozen=True)
class BalanceNotice:
    last4: str
    balance_minor: int
    as_of: date


def _minor(amount: str) -> int | None:
    whole, _, fraction = amount.replace(",", "").partition(".")
    if not whole.isdigit():
        return None
    return int(whole) * 100 + int((fraction + "00")[:2] or 0)


def _date(day: str, month: str, year: str) -> date | None:
    number = int(month) if month.isdigit() else _MONTHS.get(month.lower())
    if number is None:
        return None
    full_year = int(year) + 2000 if len(year) == 2 else int(year)
    try:
        return date(full_year, number, int(day))
    except ValueError:
        return None


def read(body: str) -> BalanceNotice | None:
    """The one balance a notice states, or ``None`` (none, several, or a debit balance)."""
    found = {
        (match.group("last4"), match.group("amount"), match.group("day", "month", "year"))
        for pattern in _NOTICE_RES
        for match in pattern.finditer(body or "")
        if not match.group("dr")
    }
    if len(found) != 1:
        return None
    last4, amount, (day, month, year) = found.pop()
    balance_minor = _minor(amount)
    as_of = _date(day, month, year)
    if balance_minor is None or as_of is None:
        return None
    return BalanceNotice(last4=last4, balance_minor=balance_minor, as_of=as_of)


def institution_of(dkim_domain: str | None) -> str | None:
    """The bank that signed the notice; only a bank may state an account's balance."""
    if sender_class(dkim_domain) != "bank":
        return None
    return institution_for_domain(dkim_domain)


async def _account(
    db: AsyncSession, user_id: str, institution: str, last4: str
) -> FinanceAccount | None:
    account, _archived = await accounts.find_account(
        db, user_id, institution=institution, last4=last4, kind="bank"
    )
    if account is None or account.discovered:
        return None
    return account


def _near_payday(day: date, payday_day: int) -> bool:
    for offset in (-1, 0, 1):
        index = day.month - 1 + offset
        payday = windows.clamp_day(day.year + index // 12, index % 12 + 1, payday_day)
        if abs((day - payday).days) <= SALARY_WINDOW_DAYS:
            return True
    return False


_SUMMARY_DAY = re.compile(r"balance as of (\d{4}-\d{2}-\d{2})$")


async def _adjacent_notice(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    institution: str,
    notice: BalanceNotice,
    *,
    before: bool,
) -> BalanceNotice | None:
    """This account's stored notice just before ``notice`` (``before``) or just after
    it, at most a week apart; ``None`` when there is none."""
    result = await db.execute(
        select(FinanceSourceRecord).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.kind == KIND,
            FinanceSourceRecord.id != record.id,
            FinanceSourceRecord.summary.like(f"%••{notice.last4} balance as of %"),
            FinanceSourceRecord.raw_body_encrypted.is_not(None),
        )
    )
    best: tuple[date, FinanceSourceRecord] | None = None
    for candidate in result.scalars().all():
        if institution_of(candidate.dkim_domain) != institution:
            continue
        match = _SUMMARY_DAY.search(candidate.summary or "")
        if match is None:
            continue
        day = date.fromisoformat(match.group(1))
        if before:
            near = notice.as_of - _MAX_AGE <= day < notice.as_of
            closer = best is None or day > best[0]
        else:
            near = notice.as_of < day <= notice.as_of + _MAX_AGE
            closer = best is None or day < best[0]
        if near and closer:
            best = (day, candidate)
    if best is None:
        return None
    try:
        earlier = read(decrypt_body(best[1].raw_body_encrypted))
    except Exception:  # noqa: BLE001 - an unreadable body is no evidence
        return None
    if earlier is None or earlier.last4 != notice.last4:
        return None
    return earlier


async def _movement(
    db: AsyncSession, user_id: str, row: FinanceTransaction, account_id: str
) -> int:
    """What a row did to the bank balance; a transfer on it follows its evidence."""
    if row.account_id == account_id and row.direction == "transfer":
        from app.domains.finance.capture import own_money  # capture imports service

        if await own_money.side_of(db, user_id, row) == "credit":
            return int(row.amount_minor or 0)
    return wallets.movement(row, account_id)


async def _learn_salary(
    db: AsyncSession,
    user_id: str,
    account: FinanceAccount,
    previous: tuple[int, date],
    notice: BalanceNotice,
) -> None:
    """Record the rise no booked row explains as the salary, when it looks like one."""
    previous_minor, previous_day = previous
    if not previous_day < notice.as_of <= previous_day + _MAX_AGE:
        return
    settings = await service.get_settings(db, user_id)
    if not _near_payday(notice.as_of, settings.payday_day):
        return
    rows = (
        (
            await db.execute(
                select(FinanceTransaction).where(
                    FinanceTransaction.user_id == user_id,
                    FinanceTransaction.deleted_at.is_(None),
                    FinanceTransaction.status == "posted",
                    or_(
                        FinanceTransaction.account_id == account.id,
                        FinanceTransaction.counter_account_id == account.id,
                    ),
                    FinanceTransaction.occurred_on > previous_day,
                    FinanceTransaction.occurred_on <= notice.as_of,
                )
            )
        )
        .scalars()
        .all()
    )
    net = 0
    for row in rows:
        net += await _movement(db, user_id, row, account.id)
    rise = notice.balance_minor - (previous_minor + net)
    if rise >= SALARY_MIN_MINOR:
        await salary.record(db, user_id, amount_minor=rise, seen_on=notice.as_of, stated=False)


async def apply(
    db: AsyncSession,
    user_id: str,
    record: FinanceSourceRecord,
    notice: BalanceNotice,
) -> FinanceAccount | None:
    """Set the account's balance from one notice; the account it moved, else ``None``.
    Learns the salary from the rise since the account's previous notice."""
    institution = institution_of(record.dkim_domain)
    if institution is None:
        return None
    tz = await user_tz(db, user_id)
    if record.received_at is not None:
        received_day = record.received_at.replace(tzinfo=UTC).astimezone(tz).date()
        if not received_day - _MAX_AGE <= notice.as_of <= received_day:
            return None
    account = await _account(db, user_id, institution, notice.last4)
    if account is None:
        return None
    # "As of 03-DEC" is that day's closing balance: the end of the owner-local day.
    local = datetime.combine(notice.as_of, dt_time(23, 59, 59), tzinfo=tz)
    stated_at = local.astimezone(UTC).replace(tzinfo=None)
    before = (account.balance_minor, account.balance_as_of)
    # Mails are processed newest first, so either of a pair may come second: measure
    # this notice against the one before it and the one after it against this one.
    earlier = await _adjacent_notice(db, user_id, record, institution, notice, before=True)
    if earlier is not None:
        await _learn_salary(db, user_id, account, (earlier.balance_minor, earlier.as_of), notice)
    later = await _adjacent_notice(db, user_id, record, institution, notice, before=False)
    if later is not None:
        await _learn_salary(db, user_id, account, (notice.balance_minor, notice.as_of), later)
    await accounts.update_balance(db, user_id, account, notice.balance_minor, stated_at)
    return account if (account.balance_minor, account.balance_as_of) != before else None


def summary(institution: str | None, notice: BalanceNotice) -> str:
    bank = institution or "Bank"
    return f"{bank} ••{notice.last4} balance as of {notice.as_of.isoformat()}"[:255]


async def backfill(db: AsyncSession, user_id: str) -> int:
    """Re-read bank mail settled as ``other`` before this reader, and notices read
    before salary learning (v2); the balances moved."""
    result = await db.execute(
        select(FinanceSourceRecord)
        .where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.parse_state == "ignored",
            FinanceSourceRecord.kind.in_(("other", KIND)),
            FinanceSourceRecord.raw_body_encrypted.is_not(None),
        )
        .order_by(FinanceSourceRecord.received_at.asc())
    )
    found: list[tuple[FinanceSourceRecord, BalanceNotice]] = []
    for record in result.scalars().all():
        if institution_of(record.dkim_domain) is None:
            continue
        try:
            notice = read(decrypt_body(record.raw_body_encrypted))
        except Exception:  # noqa: BLE001 - an unreadable body is skipped
            continue
        if notice is None:
            continue
        record.kind = KIND
        record.summary = summary(institution_of(record.dkim_domain), notice)
        record.parse_note = "Not read: balance notice."
        found.append((record, notice))
    await db.flush()  # label every notice first: each finds "the one before" by summary
    moved = 0
    for record, notice in found:
        if await apply(db, user_id, record, notice) is not None:
            moved += 1
    await db.flush()
    return moved


async def backfill_once(db: AsyncSession, user_id: str) -> None:
    """:func:`backfill` once per owner (marker: a ``finance_import_cursors`` row,
    source ``balance-notices``); never raises (the next pass retries)."""
    result = await db.execute(
        select(FinanceImportCursor).where(
            FinanceImportCursor.user_id == user_id,
            FinanceImportCursor.source == BACKFILL_SOURCE,
        )
    )
    marker = result.scalar_one_or_none()
    if marker is not None and marker.watermark == BACKFILL_VERSION:
        return
    try:
        moved = await backfill(db, user_id)
        if marker is None:
            marker = FinanceImportCursor(user_id=user_id, source=BACKFILL_SOURCE)
            db.add(marker)
        marker.watermark = BACKFILL_VERSION
        marker.last_synced_at = pipeline.utcnow()
        await db.commit()
        logger.info("finance balance notice backfill user=%s moved=%d", user_id, moved)
    except Exception:  # noqa: BLE001 - the next pass retries
        await db.rollback()
        logger.exception("finance balance notice backfill failed user=%s", user_id)
