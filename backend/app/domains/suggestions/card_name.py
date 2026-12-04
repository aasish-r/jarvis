"""A credit card's name question in the bell: ``card_name`` (#563).

The finance domain asks about every live, confirmed card still on its default name
("HDFC Bank Credit Card") once no mail of its own names it
(``finance/card_names.py``): one item, "What do you call HDFC Bank Credit Card
••6148?". This module only owns what the bell needs to know about the type: its
name, its rank and that it is answered in place, never approved or opened, so the
suggestions domain never imports finance.

**It never opens a chat.** The bell answers it in place through
``PATCH /api/finance/accounts/{account_id}`` ``{"name": ...}``; the item then
resolves itself. The open route refuses this type (``409 answer_in_bell``).

``parsed_data``: ``{"account_id", "name" (the card's current name), "last4",
"institution"}``.
"""

from __future__ import annotations

CARD_NAME = "card_name"

# Bell order: with the Money account questions (rank 4), like an unconfirmed account.
CARD_NAME_RANK = 4


def is_card_name(suggestion_type: str | None) -> bool:
    return suggestion_type == CARD_NAME


__all__ = ["CARD_NAME", "CARD_NAME_RANK", "is_card_name"]
