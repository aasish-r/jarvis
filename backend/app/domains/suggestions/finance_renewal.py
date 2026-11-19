"""Renewal prompts in the bell: the ``finance_renewal`` suggestion type (#521).

A Bill about to renew asks "Worth renewing?" once per cycle. The finance domain
raises the item (``finance/renewal.py``) and answers it; this module only owns
what the bell needs to know about the type: its name, its rank and that it is
opened, never approved, so the suggestions domain never imports finance.

An item is keyed ``(bill_id, cycle)``: ``cycle`` is the ISO date the Bill renews
on. ``parsed_data`` carries ``bill_id``, ``cycle``, ``bill_name``, ``amount_minor``
and ``recurrence``; once answered, ``answer`` is ``keep`` | ``cancel`` |
``not_now`` | ``never``.
"""

from __future__ import annotations

FINANCE_RENEWAL = "finance_renewal"

# Bell order: after the coaching agenda and every other suggestion, above every
# Money question (see ``finance_review``: account 4, row 5). A renewal is
# time-bound (the Bill renews within the week); a Money question can wait.
RENEWAL_RANK = 3

ANSWERS: tuple[str, ...] = ("keep", "cancel", "not_now", "never")


def is_finance_renewal(suggestion_type: str | None) -> bool:
    return suggestion_type == FINANCE_RENEWAL


__all__ = ["ANSWERS", "FINANCE_RENEWAL", "RENEWAL_RANK", "is_finance_renewal"]
