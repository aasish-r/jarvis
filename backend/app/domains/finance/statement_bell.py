"""Statement password needs in the bell: ``finance_statement_password`` items (#537).

``card_statements.questions`` (one per card whose statement is locked, and one per
loan whose lender report is locked, #541) is mirrored
into ``Suggestion`` rows, keyed by the card's account id. A reconcile, not an event
log: one item per card, resolved by the system once the card no longer needs a
password (``approved``) or went away (``dismissed``), re-opened if the need comes
back, and never re-raised after the owner dismissed it. The item carries no secret
and opens Money settings, never a chat.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.effects import EffectResource, write_effect
from app.domains.finance.capture import card_statements
from app.domains.suggestions.finance_statement_password import FINANCE_STATEMENT_PASSWORD
from app.domains.suggestions.models import Suggestion

RESOLVED_BY_SYSTEM = "system"


def _account_id(suggestion: Suggestion) -> str:
    return str((suggestion.parsed_data or {}).get("account_id") or "")


def _fields(question: card_statements.Question) -> tuple[str, dict[str, Any]]:
    if question.kind == "loan":
        body = f"Password for {question.account_name} statement?"
        if question.status == "wrong_password":
            body = f"Statement password not accepted: {question.account_name}"
    else:
        body = f"Statement password needed: {question.account_name}"
        if question.status == "wrong_password":
            body = f"Statement password not accepted: {question.account_name}"
    parsed = {
        "account_id": question.account_id,
        "account_name": question.account_name,
        "issuer": question.issuer,
        "status": question.status,
    }
    if question.kind != "credit_card":
        parsed["kind"] = question.kind
    return body, parsed


async def sync_statement_password_bell(db: AsyncSession, user_id: str) -> bool:
    """Reconcile the owner's statement-password items with the locked cards and loans."""
    questions = {q.account_id: q for q in await card_statements.questions(db, user_id)}
    existing = (
        (
            await db.execute(
                select(Suggestion)
                .where(Suggestion.user_id == user_id, Suggestion.type == FINANCE_STATEMENT_PASSWORD)
                .order_by(Suggestion.created_at, Suggestion.id)
            )
        )
        .scalars()
        .all()
    )
    changed = False
    by_card: dict[str, Suggestion] = {}
    for item in existing:
        card = _account_id(item)
        if item.status == "pending":
            if card not in questions or card in by_card:
                item.status = "approved" if card not in by_card else "dismissed"
                item.resolved_at = datetime.now(UTC)
                item.parsed_data = {**(item.parsed_data or {}), "resolved_by": RESOLVED_BY_SYSTEM}
                changed = True
                continue
            by_card[card] = item
        else:
            by_card.setdefault(card, item)

    for card, question in questions.items():
        item = by_card.get(card)
        if (
            item is not None
            and item.status == "dismissed"
            and (item.parsed_data or {}).get("resolved_by") != RESOLVED_BY_SYSTEM
        ):
            continue  # the owner's dismissal sticks
        if item is None:
            item = Suggestion(user_id=user_id, type=FINANCE_STATEMENT_PASSWORD, body_text="")
            db.add(item)
        body, parsed = _fields(question)
        if item.status != "pending" or item.body_text != body or item.parsed_data != parsed:
            item.status = "pending"
            item.resolved_at = None
            item.body_text = body
            item.parsed_data = parsed
            changed = True
    if changed:
        await db.flush()
        write_effect(EffectResource.suggestions)
    return changed


__all__ = ["RESOLVED_BY_SYSTEM", "sync_statement_password_bell"]
