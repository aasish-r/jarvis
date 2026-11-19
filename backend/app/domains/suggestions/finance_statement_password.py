"""A card's statement password need in the bell: ``finance_statement_password`` (#537).

A card statement the code cannot open (no known pattern, or the saved password is
wrong) is a quiet Money question that lives in Money settings. The finance domain
mirrors it here (``finance/statement_bell.py``), one item per card; this module only
owns what the bell needs to know about the type: its name, its rank and that it is
opened, never approved, so the suggestions domain never imports finance.

**It never opens a chat.** A password must never be typed to the LLM, so the open
route refuses this type and the bell sends the owner to Money settings instead.

An item is keyed by ``account_id``. ``parsed_data`` carries ``account_id``,
``account_name``, ``issuer`` and ``status`` (``needs_password`` | ``wrong_password``);
never a password, an identity value or a statement figure.
"""

from __future__ import annotations

FINANCE_STATEMENT_PASSWORD = "finance_statement_password"  # noqa: S105  # pragma: allowlist secret

# Bell order: with the Money account questions (rank 4); the card is blocked until
# the owner answers, like an unconfirmed account.
STATEMENT_PASSWORD_RANK = 4


def is_finance_statement_password(suggestion_type: str | None) -> bool:
    return suggestion_type == FINANCE_STATEMENT_PASSWORD


__all__ = [
    "FINANCE_STATEMENT_PASSWORD",
    "STATEMENT_PASSWORD_RANK",
    "is_finance_statement_password",
]
