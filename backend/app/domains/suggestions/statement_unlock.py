"""A locked statement's unlock need in the bell: ``statement_unlock`` (#543).

The finance domain mirrors what its locked statements wait on into the bell
(``finance/statement_bell.py``): one item per missing private fact (keyed
``field:scope``), however many statements wait on it, and one per locked account
or CAS scope when every format failed and only the password is left. This module
only owns what the bell needs to know about the type: its name, its rank and that
it is answered in place, never approved or opened, so the suggestions domain never
imports finance.

**It never opens a chat.** A fact or a password must never be typed to the LLM:
the open route refuses this type, and the bell answers it in place through
``POST /api/finance/unlock/fact`` and ``POST /api/finance/unlock/password``.

``parsed_data`` is ``finance/capture/unlock_contract.StatementUnlockData``: the
fact's label and the statements it stands for, or the formats tried (named
fields only). Never a value, a password or a statement figure.
"""

from __future__ import annotations

STATEMENT_UNLOCK = "statement_unlock"

# Bell order: with the Money account questions (rank 4); the statement is blocked
# until the owner answers, like an unconfirmed account.
STATEMENT_UNLOCK_RANK = 4


def is_statement_unlock(suggestion_type: str | None) -> bool:
    return suggestion_type == STATEMENT_UNLOCK


__all__ = ["STATEMENT_UNLOCK", "STATEMENT_UNLOCK_RANK", "is_statement_unlock"]
