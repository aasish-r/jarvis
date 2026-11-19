"""Money questions in the bell: the ``finance_review`` suggestion type.

A Money question the code cannot settle ("Is HDFC Bank ••9556 yours?",
"₹3,883 at Sri Sita Rama Fuels — fuel or travel?") waits in the bell like any
other item. The finance domain raises and resolves these rows
(``finance/review_bell.py``) after every ledger write; this module only owns
what the bell needs to know about the type — its name, its rank and that it is
opened, never approved — so the suggestions domain never imports finance.

``parsed_data`` carries ``ref_type`` (``account`` | ``row``), ``ref_id``,
``transaction_id`` (the row the review shows), ``account_id``, ``question``,
``waiting_count``, ``amount_minor``, ``occurred_on`` and ``queue_remaining``
(how many more open Money questions wait on Money beyond the bell's items).
"""

from __future__ import annotations

from typing import Any

FINANCE_REVIEW = "finance_review"

# Bell order: after the coaching agenda, every other suggestion and renewal
# prompts (rank 3), account questions before row questions (see
# ``coaching.sort_bell_order``).
ACCOUNT_RANK = 4
ROW_RANK = 5


def is_finance_review(suggestion_type: str | None) -> bool:
    return suggestion_type == FINANCE_REVIEW


def bell_rank(parsed_data: dict[str, Any] | None) -> int:
    return ACCOUNT_RANK if (parsed_data or {}).get("ref_type") == "account" else ROW_RANK


__all__ = ["ACCOUNT_RANK", "FINANCE_REVIEW", "ROW_RANK", "bell_rank", "is_finance_review"]
