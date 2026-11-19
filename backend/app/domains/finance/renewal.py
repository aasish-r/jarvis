"""Renewal prompts: "Worth renewing?" before a Bill renews (#521).

A daily job (``core/scheduler.py``) asks, per owner at their local morning, about
each active Bill whose ``renewal_prompt`` is ``on``. The Bill's setting is the
owner's consent, so this is an **owner-declared reminder** like a task reminder:
it is not gated by the coach push ladder (``settings/push.py``) and adds no
``Initiation`` class. It rides the notifications schedule (the push channels) and
the bell (a ``finance_renewal`` suggestion), and it is never prepended to a chat
reply (Ruling 20).

Three halves live here:

* **The gate** (:func:`renewal_gate`): a pure function over :class:`RenewalFacts`.
  Yearly Bills and card annual fees always prompt once, 7 days before renewal.
  A monthly Bill prompts at most once a quarter, and only when its value looks
  doubtful: it got back less than it cost, nothing came of it this cycle (only
  after it has had one cycle of attached payments: the cold-start rule), or its
  price went up.
* **The raise** (:func:`raise_due_renewals`): gathers the facts, applies the gate
  and, idempotently per ``(Bill, cycle)``, creates the bell item and schedules the
  push. ``cycle`` is the day the Bill renews on.
* **The answers** (:func:`answer_renewal`): Keep, Cancel, Not now and Don't raise
  again, each resolving the item; Cancel stops the Bill and Don't raise again
  sets ``renewal_prompt`` to ``never`` (reversible in the Bill's settings).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance import service, windows
from app.domains.finance.models import FinanceBill, FinanceTransaction
from app.domains.finance.money import format_inr
from app.domains.notifications import service as notifications
from app.domains.suggestions.finance_renewal import ANSWERS, FINANCE_RENEWAL
from app.domains.suggestions.models import Suggestion

logger = logging.getLogger(__name__)

#: A renewal prompt goes out this many days before the Bill renews.
LEAD_DAYS = 7
#: A monthly Bill is asked about at most once in this many days.
MONTHLY_COOLDOWN_DAYS = 90
#: The owner-local hour the daily job raises prompts at.
LOCAL_HOUR = 9

NOTIFICATION_KIND = "finance_renewal"
RESOLVED_BY_SYSTEM = "system"


# --- The gate: pure ------------------------------------------------------------


@dataclass(frozen=True)
class RenewalFacts:
    """What the gate needs to know about one Bill's coming renewal."""

    recurrence: str
    days_until: int
    """Whole days from today to the renewal (0 = today)."""
    paid_minor: int = 0
    got_back_minor: int = 0
    """This cycle's value ledger; zeros while it has neither paid nor given back."""
    cycle_payments: int = 0
    """Payments attached to this cycle."""
    has_use: bool = False
    """Value came back this cycle (a link, a saving, cashback)."""
    earlier_payments: int = 0
    """Payments attached before this cycle began (the cold-start rule's evidence)."""
    price_up: bool = False
    """This cycle's price is above the previous cycle's."""
    days_since_last_prompt: int | None = None
    """Days since this Bill was last raised; ``None`` when it never was."""


@dataclass(frozen=True)
class RenewalDecision:
    prompt: bool
    reason: str


def renewal_gate(facts: RenewalFacts) -> RenewalDecision:
    """Whether to ask "Worth renewing?" now, and why.

    Pure: no database and no clock. ``reason`` is the first rule that decided it.
    """
    if facts.recurrence not in ("monthly", "yearly"):
        return RenewalDecision(False, "not_recurring")
    if not 0 <= facts.days_until <= LEAD_DAYS:
        return RenewalDecision(False, "not_due")
    if facts.recurrence == "yearly":
        return RenewalDecision(True, "yearly")
    if (
        facts.days_since_last_prompt is not None
        and facts.days_since_last_prompt < MONTHLY_COOLDOWN_DAYS
    ):
        return RenewalDecision(False, "asked_this_quarter")
    if facts.paid_minor > 0 and facts.got_back_minor < facts.paid_minor:
        return RenewalDecision(True, "value_below_cost")
    if facts.cycle_payments == 0 and not facts.has_use and facts.earlier_payments > 0:
        # "No use this cycle" is only a signal once the Bill has proven it can be
        # tracked: before one cycle of attached payments, silence means nothing.
        return RenewalDecision(True, "no_use")
    if facts.price_up:
        return RenewalDecision(True, "price_up")
    return RenewalDecision(False, "value_ok")


# --- Gathering the facts -------------------------------------------------------


@dataclass(frozen=True)
class BillRenewal:
    """One Bill's coming renewal: the cycle key and the facts the gate read."""

    bill: FinanceBill
    cycle: date
    """The day the Bill renews on; with the Bill, the prompt's key."""
    facts: RenewalFacts


async def _earlier_payments(
    db: AsyncSession, user_id: str, bill: FinanceBill, *, cycle_start: date
) -> list[FinanceTransaction]:
    """Payments that attach to the Bill and were dated on/before the cycle started."""
    if not bill.payee_match_key:
        return []
    result = await db.execute(
        select(FinanceTransaction)
        .where(
            *service._spending_conditions(
                user_id, date(1970, 1, 1), cycle_start, direction="expense"
            ),
            FinanceTransaction.status == "posted",
        )
        .order_by(FinanceTransaction.occurred_on, FinanceTransaction.created_at)
    )
    return [
        row
        for row in result.scalars().all()
        if service.payee_key_of(row.counterparty, row.merchant) == bill.payee_match_key
    ]


async def _raised_days(
    db: AsyncSession, user_id: str, bill_id: str
) -> tuple[set[str], date | None]:
    """The cycles already raised for the Bill (any status) and the latest raise day."""
    items = await _items_for_bill(db, user_id, bill_id)
    cycles = {str((item.parsed_data or {}).get("cycle")) for item in items}
    raised = [
        date.fromisoformat(str((item.parsed_data or {}).get("raised_on")))
        for item in items
        if (item.parsed_data or {}).get("raised_on")
    ]
    return cycles, max(raised) if raised else None


async def renewal_facts(
    db: AsyncSession,
    user_id: str,
    bill: FinanceBill,
    *,
    today: date,
    last_raised_on: date | None = None,
) -> BillRenewal:
    """The gate's inputs for the Bill's next renewal, read from the ledger."""
    cycle = windows.bill_next_due(bill.due_on, bill.recurrence, today)
    cycle_start = windows.bill_cycle_start(bill.recurrence, cycle)
    payments = await service.bill_cycle_payments(db, user_id, bill, occurrence=cycle, through=today)
    value = await service.bill_value_for(
        db, user_id, bill, occurrence=cycle, through=today, payments=payments
    )
    earlier = await _earlier_payments(db, user_id, bill, cycle_start=cycle_start)
    previous_start = windows.bill_cycle_start(bill.recurrence, cycle_start)
    previous = [row for row in earlier if row.occurred_on > previous_start]
    price_up = False
    if previous:
        current = payments[-1].my_share_minor if payments else bill.amount_minor
        price_up = current > previous[-1].my_share_minor
    facts = RenewalFacts(
        recurrence=bill.recurrence,
        days_until=(cycle - today).days,
        paid_minor=value.paid_minor if value else 0,
        got_back_minor=value.got_back_minor if value else 0,
        cycle_payments=len(payments),
        has_use=bool(value and value.last_used_on is not None),
        earlier_payments=len(earlier),
        price_up=price_up,
        days_since_last_prompt=(today - last_raised_on).days if last_raised_on else None,
    )
    return BillRenewal(bill=bill, cycle=cycle, facts=facts)


# --- The bell item and the push -------------------------------------------------


def _ref(bill_id: str, cycle: date | str) -> str:
    return f"{bill_id}:{cycle}"


async def _items_for_bill(db: AsyncSession, user_id: str, bill_id: str) -> list[Suggestion]:
    result = await db.execute(
        select(Suggestion)
        .where(
            Suggestion.user_id == user_id,
            Suggestion.type == FINANCE_RENEWAL,
            Suggestion.parsed_data["bill_id"].as_string() == bill_id,
        )
        .order_by(Suggestion.created_at, Suggestion.id)
    )
    return list(result.scalars().all())


async def find_item(
    db: AsyncSession, user_id: str, bill_id: str, cycle: date | str
) -> Suggestion | None:
    """The bell item for ``(Bill, cycle)`` in any status, or ``None``."""
    for item in await _items_for_bill(db, user_id, bill_id):
        if str((item.parsed_data or {}).get("cycle")) == str(cycle):
            return item
    return None


def _line(bill: FinanceBill, cycle: date) -> str:
    return f"{bill.name} renews on {cycle:%d %b} ({format_inr(bill.amount_minor)})."


async def _raise(db: AsyncSession, user_id: str, renewal: BillRenewal, reason: str, today: date):
    bill, cycle = renewal.bill, renewal.cycle
    body = _line(bill, cycle)
    item = Suggestion(
        user_id=user_id,
        type=FINANCE_RENEWAL,
        body_text=body,
        status="pending",
        parsed_data={
            "bill_id": bill.id,
            "cycle": cycle.isoformat(),
            "bill_name": bill.name,
            "amount_minor": bill.amount_minor,
            "recurrence": bill.recurrence,
            "reason": reason,
            "raised_on": today.isoformat(),
        },
    )
    db.add(item)
    await db.flush()  # the push links to the bell item by id
    # The push: the same schedule a task reminder rides. Unique per (user, kind,
    # ref), so a replay rewrites this row rather than sending a second push.
    await notifications.schedule(
        db,
        user_id,
        kind=NOTIFICATION_KIND,
        title="Worth renewing?",
        body=body,
        deep_link=f"/?suggestion={item.id}",
        send_at=datetime.now(UTC),
        ref_id=_ref(bill.id, cycle),
    )
    await db.flush()
    return item


async def resolve_pending_for_bill(db: AsyncSession, user_id: str, bill_id: str) -> int:
    """Take the Bill's pending renewal items out of the bell (it stopped, was deleted
    or the owner asked never to be asked); the owner's own answers are not touched."""
    changed = 0
    for item in await _items_for_bill(db, user_id, bill_id):
        if item.status != "pending":
            continue
        _resolve(item, "dismissed", answer=None, by=RESOLVED_BY_SYSTEM)
        await notifications.cancel_by_ref(
            db, user_id, NOTIFICATION_KIND, _ref(bill_id, (item.parsed_data or {}).get("cycle"))
        )
        changed += 1
    if changed:
        write_effect(EffectResource.suggestions)
    return changed


def _resolve(item: Suggestion, status: str, *, answer: str | None, by: str | None = None) -> None:
    item.status = status
    item.resolved_at = datetime.now(UTC)
    parsed = {**(item.parsed_data or {})}
    if answer:
        parsed["answer"] = answer
    if by:
        parsed["resolved_by"] = by
    # Reassign (not mutate) so the JSON column sees the change.
    item.parsed_data = parsed


async def raise_due_renewals(db: AsyncSession, user_id: str, *, today: date) -> list[Suggestion]:
    """Raise this owner's renewal prompts that are due today. Idempotent per (Bill, cycle).

    First retires pending items that went stale (the Bill stopped, the owner
    switched prompts off, or the renewal day has passed), then walks the active
    Bills with ``renewal_prompt`` on, asks the gate, and raises one item (bell +
    push) for each Bill it says yes to and that has no item for its cycle yet.
    """
    bills = {bill.id: bill for bill in await service.list_bills(db, user_id)}
    pending = (
        (
            await db.execute(
                select(Suggestion).where(
                    Suggestion.user_id == user_id,
                    Suggestion.type == FINANCE_RENEWAL,
                    Suggestion.status == "pending",
                )
            )
        )
        .scalars()
        .all()
    )
    for item in pending:
        parsed = item.parsed_data or {}
        bill = bills.get(str(parsed.get("bill_id")))
        cycle = date.fromisoformat(str(parsed.get("cycle")))
        if bill is None or bill.renewal_prompt != "on" or cycle < today:
            _resolve(item, "dismissed", answer=None, by=RESOLVED_BY_SYSTEM)
            await notifications.cancel_by_ref(
                db, user_id, NOTIFICATION_KIND, _ref(str(parsed.get("bill_id")), cycle)
            )

    raised: list[Suggestion] = []
    for bill in bills.values():
        if bill.renewal_prompt != "on" or bill.recurrence not in ("monthly", "yearly"):
            continue
        cycle = windows.bill_next_due(bill.due_on, bill.recurrence, today)
        if not 0 <= (cycle - today).days <= LEAD_DAYS:
            continue
        cycles, last_raised = await _raised_days(db, user_id, bill.id)
        if cycle.isoformat() in cycles:
            continue  # already raised (or answered) for this cycle
        renewal = await renewal_facts(db, user_id, bill, today=today, last_raised_on=last_raised)
        decision = renewal_gate(renewal.facts)
        if not decision.prompt:
            continue
        raised.append(await _raise(db, user_id, renewal, decision.reason, today))
    if raised or pending:
        write_effect(EffectResource.suggestions)
    if raised:
        logger.info("Renewal prompts raised user=%s count=%d", user_id, len(raised))
    return raised


# --- Answers --------------------------------------------------------------------

_STATUS = {"keep": "approved", "cancel": "approved", "not_now": "dismissed", "never": "dismissed"}
_COPY = {
    "keep": "Kept. I won't ask again until the next renewal.",
    "cancel": "Stopped tracking it. Remember to cancel with the provider so it doesn't renew.",
    "not_now": "Okay, not now. I'll ask again next renewal.",
    "never": "Okay, I won't ask about this Bill again. You can turn it back on in its settings.",
}


@dataclass(frozen=True)
class RenewalAnswer:
    bill: FinanceBill
    item: Suggestion
    answer: str
    summary: str
    before: dict[str, Any]
    """The Bill's earlier ``is_active`` / ``renewal_prompt``, to put back on undo."""


async def answer_renewal(
    db: AsyncSession, user_id: str, bill_id: str, cycle: str, answer: str
) -> RenewalAnswer:
    """Apply one of the four answers to the Bill's renewal prompt for ``cycle``.

    Keep resolves the cycle; Cancel also stops the Bill; Not now resolves it
    without touching the Bill (the next cycle is a new key, so it is asked again
    then); Don't raise again also sets ``renewal_prompt`` to ``never``. The item
    must still be pending: an answered or retired prompt is a ``ValueError``.
    """
    if answer not in ANSWERS:
        raise ValueError(f"A renewal answer is one of {', '.join(ANSWERS)}.")
    bill = await service.get_bill(db, user_id, bill_id)
    if bill is None:
        raise LookupError(f"Bill '{bill_id}' was not found.")
    item = await find_item(db, user_id, bill_id, cycle)
    if item is None or item.status != "pending":
        raise ValueError("That renewal was already answered.")
    before = {"is_active": bill.is_active, "renewal_prompt": bill.renewal_prompt}
    _resolve(item, _STATUS[answer], answer=answer)
    await notifications.cancel_by_ref(db, user_id, NOTIFICATION_KIND, _ref(bill_id, cycle))
    if answer == "cancel":
        await service.update_bill(db, user_id, bill, {"is_active": False})
    elif answer == "never":
        await service.update_bill(db, user_id, bill, {"renewal_prompt": "never"})
    await db.flush()
    write_effect(EffectResource.suggestions)
    return RenewalAnswer(bill=bill, item=item, answer=answer, summary=_COPY[answer], before=before)


async def reopen_renewal(
    db: AsyncSession, user_id: str, bill_id: str, cycle: str, before: dict[str, Any]
) -> bool:
    """Undo an answer: put the Bill's settings back and re-open the item for the cycle.

    The push was already cancelled by the answer and is not re-sent: the owner just
    asked to take the answer back, so the bell item is the whole prompt again.
    """
    bill = await service.get_bill(db, user_id, bill_id)
    if bill is None:
        return False
    await service.update_bill(
        db,
        user_id,
        bill,
        {
            "is_active": bool(before.get("is_active", True)),
            "renewal_prompt": before.get("renewal_prompt") or "on",
        },
    )
    item = await find_item(db, user_id, bill_id, cycle)
    if item is not None and item.status != "pending":
        item.status = "pending"
        item.resolved_at = None
        parsed = {**(item.parsed_data or {})}
        parsed.pop("answer", None)
        parsed.pop("resolved_by", None)
        item.parsed_data = parsed
        write_effect(EffectResource.suggestions)
    return True


__all__ = [
    "LEAD_DAYS",
    "LOCAL_HOUR",
    "MONTHLY_COOLDOWN_DAYS",
    "NOTIFICATION_KIND",
    "BillRenewal",
    "RenewalAnswer",
    "RenewalDecision",
    "RenewalFacts",
    "answer_renewal",
    "find_item",
    "raise_due_renewals",
    "renewal_facts",
    "renewal_gate",
    "reopen_renewal",
    "resolve_pending_for_bill",
]
