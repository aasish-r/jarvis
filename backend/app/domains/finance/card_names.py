"""Credit cards get their real names (#563).

A card Jarvis discovers is named after its bank ("HDFC Bank Credit Card",
``capture/accounts.account_name``), and nine cards at one bank differ only by four
digits. Three things give a card its real name:

- **Mail.** :func:`name_from_subject` reads a subject that names the product ("Your
  HDFC Bank - Regalia Gold Credit Card Statement" → "HDFC Regalia Gold"). After every
  email pass (``processor.run_after_sync``) :func:`name_cards_from_mail` names each
  live, confirmed card still on its default name from the newest naming subject among
  its own mail: the statements attached to it and the source records behind its
  rows.
- **The bell.** A card no mail names is asked about once: one ``card_name`` item,
  "What do you call HDFC Bank Credit Card ••6148?", answered in place by
  ``PATCH /api/finance/accounts/{id}``. :func:`sync_card_name_bell` reconciles the
  items: one per card on its default name, resolved by the system once the name
  changes, never re-raised after the owner dismissed it.
- **The owner.** Any other name is the owner's (Money, the bell, or the Assistant's
  ``finance.rename_account``) and is never overwritten.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance.capture.accounts import account_name, institution_key
from app.domains.finance.capture.models import (
    FinanceCaptureCandidate,
    FinanceCardStatement,
    FinanceSourceRecord,
)
from app.domains.finance.models import FinanceAccount, FinanceTransaction
from app.domains.suggestions.card_name import CARD_NAME
from app.domains.suggestions.models import Suggestion

RESOLVED_BY_SYSTEM = "system"

_CREDIT_CARD = re.compile(r"\bcredit\s+card\b", re.IGNORECASE)
# A word of a product name: capitalised ("Regalia", "NeuCoins", "ICICI", "6E").
_NAME_WORD = re.compile(r"^(?:[A-Z][\w&+'.]*|\d+[A-Za-z]\w*)$")
# Capitalised words that open a sentence, not a product.
_LEADING_WORDS = frozenset({"Your", "My", "The", "A", "An", "Our", "Dear"})
# Words that end a product name read backwards from "Credit Card": in a Title Case
# subject ("Payment Received On Your HDFC Bank Credit Card") they are the sentence.
_STOP_WORDS = frozenset(
    {
        *_LEADING_WORDS,
        "For",
        "On",
        "To",
        "Of",
        "In",
        "Into",
        "Via",
        "From",
        "At",
        "With",
        "By",
        "And",
        "Using",
        "Towards",
    }
)
# Words of a bank's name that are not its short name.
_BANK_WORDS = frozenset({"Bank", "Ltd", "Ltd.", "Limited"})


def bank_short_name(institution: str | None) -> str | None:
    """ "HDFC Bank" → "HDFC"; ``None`` when there is nothing left."""
    words = [w for w in (institution or "").split() if w not in _BANK_WORDS]
    return " ".join(words) or None


def _bank_in_subject(subject: str) -> str | None:
    match = re.search(r"\b([A-Z][A-Za-z&]*)\s+Bank\b", subject)
    return match.group(1) if match else None


def name_from_subject(subject: str | None, institution: str | None = None) -> str | None:
    """The card's name when a subject names its product, else ``None``.

    The capitalised words just before "Credit Card", without "Your" or "Bank", with
    the bank's short name kept once: "Your HDFC Bank - Regalia Gold Credit Card
    Statement" → "HDFC Regalia Gold", "Swiggy HDFC Bank Credit Card" → "Swiggy HDFC".
    "Your ICICI Bank Credit Card" names no product (only the bank), so ``None``.
    """
    if not subject:
        return None
    match = _CREDIT_CARD.search(subject)
    if match is None:
        return None
    words: list[str] = []
    for word in reversed(subject[: match.start()].split()):
        if not _NAME_WORD.match(word) or word in _STOP_WORDS:
            break
        words.insert(0, word)
    while words and words[0] in _LEADING_WORDS:
        words.pop(0)
    words = [w for w in words if w not in _BANK_WORDS]
    named_bank = _bank_in_subject(subject)
    if institution and named_bank and institution_key(named_bank) != institution_key(institution):
        return None  # another bank's card mail
    bank = bank_short_name(institution) or named_bank
    bank_words = bank.split() if bank else []
    product = [w for w in words if w not in bank_words]
    if not product or not any(any(c.isalpha() for c in w) for w in product):
        return None
    if bank_words and bank_words[0] not in words:
        # Kept once, by its first word: "Kotak Royale", never "Kotak Mahindra Kotak Royale".
        words = [bank_words[0], *words]
    return " ".join(words)


def default_card_name(account: FinanceAccount) -> str | None:
    """The name capture gives a card ("HDFC Bank Credit Card"); ``None`` without a bank."""
    if not account.institution:
        return None
    return account_name(account.institution, "credit_card")


def on_default_name(account: FinanceAccount) -> bool:
    default = default_card_name(account)
    return default is not None and account.name == default


def label(account: FinanceAccount) -> str:
    """ "HDFC Bank Credit Card ••6148" (the name alone without digits)."""
    return f"{account.name} ••{account.last4}" if account.last4 else account.name


async def _unnamed_cards(db: AsyncSession, user_id: str) -> list[FinanceAccount]:
    """Live, confirmed credit cards still on their default name."""
    rows = (
        (
            await db.execute(
                select(FinanceAccount)
                .where(
                    FinanceAccount.user_id == user_id,
                    FinanceAccount.kind == "credit_card",
                    FinanceAccount.is_archived.is_(False),
                    FinanceAccount.discovered.is_(False),
                )
                .order_by(FinanceAccount.created_at, FinanceAccount.id)
            )
        )
        .scalars()
        .all()
    )
    return [row for row in rows if on_default_name(row)]


async def _card_subjects(
    db: AsyncSession, user_id: str, account_id: str
) -> list[tuple[datetime | None, str]]:
    """The subjects of a card's own mail: its statements and the records behind its rows."""
    statement_records = select(FinanceCardStatement.source_record_id).where(
        FinanceCardStatement.user_id == user_id,
        FinanceCardStatement.account_id == account_id,
    )
    card_rows = select(FinanceTransaction.id).where(
        FinanceTransaction.user_id == user_id,
        FinanceTransaction.account_id == account_id,
    )
    row_records = select(FinanceCaptureCandidate.source_record_id).where(
        FinanceCaptureCandidate.user_id == user_id,
        or_(
            FinanceCaptureCandidate.account_id == account_id,
            FinanceCaptureCandidate.transaction_id.in_(card_rows),
        ),
    )
    result = await db.execute(
        select(FinanceSourceRecord.received_at, FinanceSourceRecord.subject).where(
            FinanceSourceRecord.user_id == user_id,
            FinanceSourceRecord.subject.is_not(None),
            or_(
                FinanceSourceRecord.id.in_(statement_records),
                FinanceSourceRecord.id.in_(row_records),
            ),
        )
    )
    return [(received_at, subject) for received_at, subject in result.all()]


async def name_cards_from_mail(db: AsyncSession, user_id: str) -> int:
    """Name each default-named card from the newest subject of its own mail that names it.

    A card the owner renamed (any name but its default) is never touched. Returns
    how many cards were named.
    """
    named = 0
    for card in await _unnamed_cards(db, user_id):
        subjects = await _card_subjects(db, user_id, card.id)
        subjects.sort(key=lambda pair: pair[0] or datetime.min, reverse=True)
        for _, subject in subjects:
            name = name_from_subject(subject, card.institution)
            if name:
                card.name = name[:120]
                named += 1
                break
    if named:
        await db.flush()
        write_effect(EffectResource.finance)
    return named


def _body(account: FinanceAccount) -> str:
    return f"What do you call {label(account)}?"


def _parsed(account: FinanceAccount) -> dict:
    return {
        "account_id": account.id,
        "name": account.name,
        "last4": account.last4,
        "institution": account.institution,
    }


def _owner_dismissed(item: Suggestion) -> bool:
    return (
        item.status == "dismissed"
        and (item.parsed_data or {}).get("resolved_by") != RESOLVED_BY_SYSTEM
    )


async def card_name_items(db: AsyncSession, user_id: str) -> list[Suggestion]:
    return list(
        (
            await db.execute(
                select(Suggestion)
                .where(Suggestion.user_id == user_id, Suggestion.type == CARD_NAME)
                .order_by(Suggestion.created_at, Suggestion.id)
            )
        )
        .scalars()
        .all()
    )


async def _held_cards(db: AsyncSession, user_id: str, cards: list[FinanceAccount]) -> set[str]:
    """Cards a statement still waiting to be read may yet name: its own card, or, for
    one not tied to a card yet, every card at its bank. Another bank's queue holds
    nothing."""
    queued = (
        await db.execute(
            select(FinanceCardStatement.account_id, FinanceCardStatement.issuer).where(
                FinanceCardStatement.user_id == user_id,
                FinanceCardStatement.status == "pending",
            )
        )
    ).all()
    held: set[str] = set()
    for account_id, issuer in queued:
        if account_id:
            held.add(account_id)
            continue
        bank = institution_key(issuer)
        held.update(card.id for card in cards if bank and institution_key(card.institution) == bank)
    return held


async def sync_card_name_bell(db: AsyncSession, user_id: str) -> bool:
    """Reconcile the owner's ``card_name`` items with the cards still on a default name.

    One item per live, confirmed card on its default name. An item resolves itself
    (``approved``, ``resolved_by: system``) once its card is named, archived or gone;
    the owner's dismissal is never overridden. No new item is raised for a card a
    statement still waiting to be read may name (:func:`_held_cards`): a question
    that vanishes a sync later is noise.
    """
    unnamed = await _unnamed_cards(db, user_id)
    wants = {card.id: card for card in unnamed}
    held_back = await _held_cards(db, user_id, unnamed)
    changed = False
    held: dict[str, Suggestion] = {}
    for item in await card_name_items(db, user_id):
        account_id = (item.parsed_data or {}).get("account_id")
        if item.status == "pending":
            duplicate = account_id in held and (
                held[account_id].status == "pending" or _owner_dismissed(held[account_id])
            )
            if account_id not in wants or duplicate:
                item.status = "dismissed" if duplicate else "approved"
                item.resolved_at = datetime.now(UTC)
                item.parsed_data = {
                    **(item.parsed_data or {}),
                    "resolved_by": RESOLVED_BY_SYSTEM,
                }
                changed = True
                continue
            if account_id not in held or not _owner_dismissed(held[account_id]):
                held[account_id] = item
        elif _owner_dismissed(item) and (
            account_id not in held or held[account_id].status != "pending"
        ):
            held[account_id] = item

    for account_id, card in wants.items():
        item = held.get(account_id)
        if item is not None and _owner_dismissed(item):
            continue  # the owner's dismissal sticks
        body, parsed = _body(card), _parsed(card)
        if item is None:
            if account_id in held_back:
                continue
            item = Suggestion(user_id=user_id, type=CARD_NAME, body_text=body, parsed_data=parsed)
            db.add(item)
            changed = True
        elif item.body_text != body or item.parsed_data != parsed:
            item.body_text = body
            item.parsed_data = parsed
            changed = True
    if changed:
        await db.flush()
        write_effect(EffectResource.suggestions)
    return changed


async def run_naming_pass(db: AsyncSession, user_id: str) -> None:
    """After an email pass: name cards from their mail, then ask about the rest."""
    await name_cards_from_mail(db, user_id)
    await sync_card_name_bell(db, user_id)


__all__ = [
    "bank_short_name",
    "card_name_items",
    "default_card_name",
    "label",
    "name_cards_from_mail",
    "name_from_subject",
    "on_default_name",
    "run_naming_pass",
    "sync_card_name_bell",
]
