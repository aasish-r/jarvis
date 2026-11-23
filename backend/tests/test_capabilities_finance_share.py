"""#542: an expense paid for someone else, read through the finance capabilities.

S1 · My share 0 + a Comment keeps an Expense and leaves Spent.
S2 · An incoming payment marked Family keeps its Comment and never counts in Came in.
S3 · Searching "dad" finds a row only by its Comment and returns it.
"""

from datetime import date

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import ListTransactionsInput, UpdateExpenseInput
from app.domains.finance import service

DAY = date(2026, 10, 30)


def _capability(name: str):
    capability = build_default_registry().get(name)
    assert capability is not None, name
    return capability


def _context(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=DAY)


async def test_my_share_zero_with_a_comment_keeps_an_expense_and_leaves_spent(db, sample_user):
    row = await service.create_transaction(
        db,
        sample_user.id,
        {"amount_minor": 234_000, "occurred_on": DAY, "merchant": "IRCTC", "head": "Travel"},
    )
    before = await service.month_cash_flow(db, sample_user.id, as_of=DAY)
    assert before.spent_minor == 234_000

    await _capability("finance.update_expense").run(
        _context(db, sample_user),
        UpdateExpenseInput(expense_id=row.id, my_share=0, note="for dad"),
    )

    updated = await service.get_transaction(db, sample_user.id, row.id)
    assert (updated.direction, updated.my_share_minor, updated.note) == ("expense", 0, "for dad")
    after = await service.month_cash_flow(db, sample_user.id, as_of=DAY)
    assert after.spent_minor == before.spent_minor - 234_000


async def test_family_on_an_income_row_is_received_and_leaves_came_in(db, sample_user):
    row = await service.create_transaction(
        db,
        sample_user.id,
        {"amount_minor": 234_000, "occurred_on": DAY, "direction": "income", "merchant": "UPI"},
    )
    before = await service.month_cash_flow(db, sample_user.id, as_of=DAY)
    assert before.income_minor == 234_000

    await _capability("finance.update_expense").run(
        _context(db, sample_user),
        UpdateExpenseInput(expense_id=row.id, direction="family", note="dad paying me back"),
    )

    updated = await service.get_transaction(db, sample_user.id, row.id)
    assert (updated.direction, updated.flow, updated.note) == (
        "family",
        "in",
        "dad paying me back",
    )
    after = await service.month_cash_flow(db, sample_user.id, as_of=DAY)
    assert after.income_minor == 0
    assert after.family_received_minor == 234_000


async def test_searching_a_name_finds_a_row_by_its_comment_and_returns_it(db, sample_user):
    await service.create_transaction(
        db,
        sample_user.id,
        {
            "amount_minor": 234_000,
            "occurred_on": DAY,
            "merchant": "IRCTC",
            "title": "Train tickets",
            "note": "for dad",
        },
    )
    await service.create_transaction(
        db,
        sample_user.id,
        {"amount_minor": 10_000, "occurred_on": DAY, "merchant": "Cafe", "title": "Coffee"},
    )

    result = await _capability("finance.list_transactions").run(
        _context(db, sample_user), ListTransactionsInput(query="dad")
    )

    assert result.output["count"] == 1
    found = result.output["transactions"][0]
    assert found["note"] == "for dad"
    assert "dad" not in f"{found['title']} {found['merchant']} {found['counterparty']}".lower()


def test_the_gift_rule_names_a_seeded_head():
    # A Head the description names but the defaults lack would be created as a duplicate.
    from app.domains.finance.models import DEFAULT_HEADS

    description = _capability("finance.log_expense").description
    named = [head for head in DEFAULT_HEADS if f"{head} Head" in description]
    assert named == ["Gifts"]


async def test_search_text_is_literal_not_a_like_pattern(db, sample_user):
    for title in ("50% off shoes", "500 rupees fuel", "under_score"):
        await service.create_transaction(
            db, sample_user.id, {"amount_minor": 10_000, "occurred_on": DAY, "title": title}
        )

    async def titles(query: str) -> list[str]:
        result = await _capability("finance.list_transactions").run(
            _context(db, sample_user), ListTransactionsInput(query=query)
        )
        return sorted(t["title"] for t in result.output["transactions"])

    assert await titles("50%") == ["50% off shoes"]
    assert await titles("_") == ["under_score"]


def test_the_prompt_sends_a_referenced_payment_to_money_not_notes():
    # Staging (#542 S7): told "the train tickets today were for dad", the model searched
    # Notes, then logged a new row with a guessed amount. The prompt names the two
    # searches that find and fix the existing row; each must load the finance tool first.
    from app.ai.assistant import ASSISTANT_SYSTEM_PROMPT
    from app.ai.tool_discovery import ToolDiscovery

    assert "already in Money" in ASSISTANT_SYSTEM_PROMPT
    assert "never guess an amount" in ASSISTANT_SYSTEM_PROMPT
    # Run 2: "tickets for dad" became Family. A purchase for someone stays an expense.
    assert "never mark it family" in ASSISTANT_SYSTEM_PROMPT
    discovery = ToolDiscovery(build_default_registry())
    for query, tool in (
        ("list transactions", "finance__list_transactions"),
        ("update expense", "finance__update_expense"),
    ):
        assert f"'{query}'" in ASSISTANT_SYSTEM_PROMPT
        assert discovery.search({"query": query})["matches"][0]["tool"] == tool
