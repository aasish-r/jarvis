"""Purchase comments become money values (ADR-0048 addendum, #T5).

A Note on an Expense that states a durable spending value is distilled into a
``money`` Memory linked to the Expense; ordinary comments produce nothing. The
LLM is faked (``FakeMoneyValueLLM`` in conftest); everything else is real: REST,
the Assistant's capabilities, the post-commit hook, the Memory rows.
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import ListTransactionsInput, LogExpenseInput, SummaryInput
from app.ai.money_value_extractor import MoneyValueDraft, MoneyValueExtractor
from app.domains.finance import money_values, service
from app.domains.memory.models import Memory
from app.domains.memory.service import forget_memory
from app.domains.settings import service as settings_service
from tests.conftest import FakeMoneyValueLLM

PASSWORD = "secret123"  # noqa: S105  # pragma: allowlist secret
COMMENT = "happy paying 4k vs my usual 2k for special-occasion clothes"
VALUE = "Willing to pay ~2x usual for special-occasion clothing"


async def _auth(client, email: str = "money-note@example.com"):
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "name": "Money"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


@pytest.fixture
def durable(monkeypatch):
    llm = FakeMoneyValueLLM(durable=True, value=VALUE)
    monkeypatch.setattr(money_values, "get_llm_client", lambda *args, **kwargs: llm)
    return llm


async def _log(client, headers, **overrides):
    payload = {
        "amount_minor": 400_000,
        "occurred_on": "2026-10-26",
        "head": "Shopping",
        "merchant": "Fabindia",
        "note": COMMENT,
    }
    payload.update(overrides)
    response = await client.post("/api/finance/transactions", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


async def _money_memories(db, user_id):
    result = await db.execute(
        select(Memory).where(Memory.user_id == user_id, Memory.category == "money")
    )
    return list(result.scalars())


async def test_a_durable_comment_is_remembered_and_the_receipt_is_on_the_row(client, db, durable):
    headers, user_id = await _auth(client)

    created = await _log(client, headers)

    assert created["remembered"]["text"] == VALUE
    [memory] = await _money_memories(db, user_id)
    assert memory.id == created["remembered"]["id"]
    assert (memory.source, memory.status) == ("finance_note", "active")
    assert (memory.source_ref_type, memory.source_ref_id) == ("finance_transaction", created["id"])
    # The receipt survives a reload, and shows up in Settings with its provenance.
    fetched = await client.get(f"/api/finance/transactions/{created['id']}", headers=headers)
    assert fetched.json()["remembered"]["text"] == VALUE
    listing = (await client.get("/api/memories", headers=headers)).json()
    assert [(m["text"], m["category"], m["source"]) for m in listing["memories"]] == [
        (VALUE, "money", "finance_note")
    ]


async def test_an_ordinary_comment_produces_nothing(client, db, fake_money_value_llm):
    headers, user_id = await _auth(client)

    created = await _log(client, headers, note="bought for Riya's birthday")

    assert created["note"] == "bought for Riya's birthday"
    assert created["remembered"] is None
    assert await _money_memories(db, user_id) == []
    assert len(fake_money_value_llm.calls) == 1  # asked, and it said no


async def test_a_multi_line_comment_keeps_its_line_breaks(client, durable):
    headers, _ = await _auth(client)

    created = await _log(client, headers, note="Line one\nline two")

    assert created["note"] == "Line one\nline two"
    assert "line two" in durable.calls[0]


async def test_editing_the_note_rewrites_then_forgets_the_value(client, db, monkeypatch):
    headers, user_id = await _auth(client)
    llm = FakeMoneyValueLLM(durable=True, value=VALUE)
    monkeypatch.setattr(money_values, "get_llm_client", lambda *args, **kwargs: llm)
    created = await _log(client, headers)

    llm.value = "Prefers paying more for durable footwear"
    edited = await client.patch(
        f"/api/finance/transactions/{created['id']}",
        headers=headers,
        json={"note": "worth paying more for shoes that last"},
    )
    assert edited.json()["remembered"]["text"] == llm.value
    [memory] = await _money_memories(db, user_id)
    assert memory.text == llm.value  # the same Memory, rewritten, not a second one

    llm.durable = False
    ordinary = await client.patch(
        f"/api/finance/transactions/{created['id']}",
        headers=headers,
        json={"note": "gift for Riya"},
    )
    assert ordinary.json()["remembered"] is None
    await db.refresh(memory)
    assert memory.status == "forgotten"


async def test_clearing_the_note_forgets_the_value_without_asking_the_model(
    client, db, monkeypatch
):
    headers, user_id = await _auth(client)
    llm = FakeMoneyValueLLM(durable=True, value=VALUE)
    monkeypatch.setattr(money_values, "get_llm_client", lambda *args, **kwargs: llm)
    created = await _log(client, headers)
    calls_before = len(llm.calls)

    cleared = await client.patch(
        f"/api/finance/transactions/{created['id']}", headers=headers, json={"note": ""}
    )

    assert cleared.json()["note"] is None
    assert cleared.json()["remembered"] is None
    assert len(llm.calls) == calls_before
    [memory] = await _money_memories(db, user_id)
    assert memory.status == "forgotten"


async def test_re_saving_an_unchanged_note_does_not_call_the_model_again(client, durable):
    headers, _ = await _auth(client)
    created = await _log(client, headers)

    await client.patch(
        f"/api/finance/transactions/{created['id']}",
        headers=headers,
        json={"note": COMMENT, "head": "Clothes"},
    )

    assert len(durable.calls) == 1


async def test_the_same_value_from_two_comments_is_one_memory(client, db, durable):
    headers, user_id = await _auth(client)

    await _log(client, headers)
    second = await _log(client, headers, merchant="Westside")

    memories = await _money_memories(db, user_id)
    assert len(memories) == 1
    assert memories[0].source_ref_id == second["id"]  # the receipt follows the latest


async def test_forgetting_from_the_receipt_removes_it_and_undo_restores_it(client, durable):
    headers, _ = await _auth(client)
    created = await _log(client, headers)
    memory_id = created["remembered"]["id"]

    forgotten = await client.delete(f"/api/memories/{memory_id}", headers=headers)
    assert forgotten.status_code == 200
    row = (await client.get(f"/api/finance/transactions/{created['id']}", headers=headers)).json()
    assert row["remembered"] is None
    assert row["note"] == COMMENT  # the comment itself stays

    restored = await client.post(f"/api/memories/{memory_id}/restore", headers=headers)
    assert restored.status_code == 200
    row = (await client.get(f"/api/finance/transactions/{created['id']}", headers=headers)).json()
    assert row["remembered"]["id"] == memory_id


async def test_a_paused_memory_setting_skips_extraction(client, db, durable):
    headers, user_id = await _auth(client)
    settings = await settings_service.get_or_create(db, user_id)
    settings.memory_enabled = False
    await db.flush()

    created = await _log(client, headers)

    assert created["remembered"] is None
    assert durable.calls == []
    assert await _money_memories(db, user_id) == []


async def test_a_failing_model_never_loses_the_note(client, db, monkeypatch):
    headers, user_id = await _auth(client)

    class Boom:
        async def complete(self, *args, **kwargs):
            raise RuntimeError("model down")

    monkeypatch.setattr(money_values, "get_llm_client", lambda *args, **kwargs: Boom())

    created = await _log(client, headers)

    assert created["note"] == COMMENT
    assert created["remembered"] is None
    assert await _money_memories(db, user_id) == []


async def test_a_captured_row_note_is_never_read_for_values(db, sample_user, durable):
    # Email-derived rows are not the owner's words.
    row = await service.create_transaction(
        db,
        sample_user.id,
        {
            "amount_minor": 100_000,
            "occurred_on": date(2026, 10, 26),
            "note": COMMENT,
            "source": "gmail",
            "external_ref": "msg-1",
        },
    )
    await db.commit()

    assert durable.calls == []
    assert await money_values.remembered_for(db, sample_user.id, [row.id]) == {}


async def test_receipts_are_owner_scoped(client, db, durable):
    headers, _ = await _auth(client)
    created = await _log(client, headers)
    other_headers, other_id = await _auth(client, "other-money@example.com")

    assert (
        await client.get(f"/api/finance/transactions/{created['id']}", headers=other_headers)
    ).status_code == 404
    assert await money_values.remembered_for(db, other_id, [created["id"]]) == {}


async def test_the_assistant_writes_a_comment_through_log_and_update(client, db, durable):
    _, user_id = await _auth(client)
    registry = build_default_registry()
    context = CapabilityContext(db=db, user_id=user_id, today=date(2026, 10, 30))

    logged = await registry.get("finance.log_expense").run(
        context,
        LogExpenseInput(amount=4000, head="Shopping", merchant="Fabindia", note=COMMENT),
    )
    await db.commit()  # the conversation commits the turn; the value follows it

    [memory] = await _money_memories(db, user_id)
    assert memory.source_ref_id == logged.output["expense_id"]
    assert memory.text == VALUE

    update = registry.get("finance.update_expense")
    await update.run(
        context,
        update.input_schema(expense_id=logged.output["expense_id"], note="bought for Riya"),
    )
    durable.durable = False
    await db.commit()
    await db.refresh(memory)
    assert memory.status == "forgotten"


async def _seed_heads_history(db, user_id, head: str, shares: list[int], merchant="Fabindia"):
    for index, share in enumerate(shares):
        await service.create_transaction(
            db,
            user_id,
            {
                "amount_minor": share,
                "occurred_on": date(2026, 9, 1 + index),
                "head": head,
                "merchant": merchant,
                "tags": ["gifts"] if index == 0 else [],
            },
        )
    await db.flush()


async def test_finance_reads_carry_the_values_and_the_usual_price(client, db, durable):
    _, user_id = await _auth(client)
    await _seed_heads_history(db, user_id, "Shopping", [100_000, 200_000, 300_000])
    await service.create_transaction(
        db,
        user_id,
        {
            "amount_minor": 400_000,
            "occurred_on": date(2026, 10, 1),
            "head": "Shopping",
            "merchant": "Fabindia",
            "note": COMMENT,
        },
    )
    await db.commit()
    registry = build_default_registry()
    context = CapabilityContext(db=db, user_id=user_id, today=date(2026, 10, 30))

    listed = await registry.get("finance.list_transactions").run(
        context, ListTransactionsInput(head="Shopping")
    )
    # Money values ride on the attached domain memory, not on the read output.
    assert "money_values" not in listed.output
    head_price = next(p for p in listed.output["usual_prices"] if p["scope"] == "head")
    # Median of 1k, 2k, 3k and the 4k purchase: 2,500.
    assert (head_price["label"], head_price["median_minor"], head_price["count"]) == (
        "Shopping",
        250_000,
        4,
    )

    logged = await registry.get("finance.log_expense").run(
        context,
        LogExpenseInput(amount=4000, head="Shopping", merchant="Fabindia", tags=["gifts"]),
    )
    # The purchase being judged is not part of its own baseline.
    scopes = {p["scope"]: p for p in logged.output["usual_prices"]}
    assert scopes["head"]["count"] == 4
    assert scopes["payee"]["label"] == "Fabindia"
    assert logged.output["money_values"] == [VALUE]

    summary = await registry.get("finance.summary").run(context, SummaryInput())
    assert "money_values" not in summary.output


async def test_a_single_purchase_is_not_a_usual_price(db, sample_user):
    await _seed_heads_history(db, sample_user.id, "Rare", [500_000])

    advice = await money_values.advice_context(
        db,
        sample_user.id,
        heads=[((await service.resolve_head(db, sample_user.id, name="Rare")).id, "Rare")],
    )

    assert advice.usual_prices == []


async def test_money_values_are_filtered_by_relevance_once_there_are_many(db, sample_user):
    from app.domains.memory import service as memory_service

    for index in range(10):
        await memory_service.remember(
            db,
            sample_user.id,
            {"text": f"Fact {index} about gadgets", "category": "money", "source": "finance_note"},
        )
    await memory_service.remember(
        db,
        sample_user.id,
        {"text": "Pays double for good shoes", "category": "money", "source": "finance_note"},
    )

    advice = await money_values.advice_context(db, sample_user.id, tags=["shoes"])

    assert advice.money_values == ["Pays double for good shoes"]


async def test_the_extractor_caps_the_value_and_treats_an_empty_value_as_none():
    class Fixed:
        def __init__(self, draft):
            self.draft = draft

        async def complete(self, *args, **kwargs):
            return self.draft

    long_value = MoneyValueExtractor(Fixed(MoneyValueDraft(durable=True, value="x " * 400)))
    assert len(await long_value.extract({}, "c") or "") <= 500
    assert (
        await MoneyValueExtractor(Fixed(MoneyValueDraft(durable=True, value="  "))).extract({}, "c")
        is None
    )
    assert (
        await MoneyValueExtractor(Fixed(MoneyValueDraft(durable=True, value="v"))).extract({}, "  ")
        is None
    )


async def test_forgetting_a_value_directly_keeps_the_note(db, sample_user, durable):
    row = await service.create_transaction(
        db,
        sample_user.id,
        {"amount_minor": 100_000, "occurred_on": date(2026, 10, 26), "note": COMMENT},
    )
    await db.commit()
    [memory] = await _money_memories(db, sample_user.id)

    await forget_memory(db, memory)

    assert row.note == COMMENT
    assert await money_values.remembered_for(db, sample_user.id, [row.id]) == {}


async def _memory_status(db, memory_id):
    row = (await db.execute(select(Memory).where(Memory.id == memory_id))).scalar_one()
    await db.refresh(row)
    return row.status


async def test_deleting_the_expense_forgets_its_value_and_restoring_brings_it_back(
    client, db, durable
):
    headers, user_id = await _auth(client)
    created = await _log(client, headers)
    memory_id = created["remembered"]["id"]

    deleted = await client.delete(f"/api/finance/transactions/{created['id']}", headers=headers)
    assert deleted.status_code == 204
    assert await _memory_status(db, memory_id) == "forgotten"

    restored = await client.post(
        f"/api/finance/transactions/{created['id']}/restore", headers=headers
    )
    assert restored.status_code == 200
    assert await _memory_status(db, memory_id) == "active"
    row = (await client.get(f"/api/finance/transactions/{created['id']}", headers=headers)).json()
    assert row["remembered"]["id"] == memory_id


async def test_a_value_the_owner_forgot_before_the_delete_stays_forgotten(client, db, durable):
    headers, _ = await _auth(client)
    created = await _log(client, headers)
    memory_id = created["remembered"]["id"]
    assert (await client.delete(f"/api/memories/{memory_id}", headers=headers)).status_code == 200

    await client.delete(f"/api/finance/transactions/{created['id']}", headers=headers)
    await client.post(f"/api/finance/transactions/{created['id']}/restore", headers=headers)

    assert await _memory_status(db, memory_id) == "forgotten"


async def test_the_assistant_delete_and_restore_follow_the_value_too(client, db, durable):
    headers, user_id = await _auth(client)
    created = await _log(client, headers)
    memory_id = created["remembered"]["id"]
    row = (
        await db.execute(
            select(service.FinanceTransaction).where(service.FinanceTransaction.id == created["id"])
        )
    ).scalar_one()

    await service.soft_delete_transaction(db, row)
    assert await _memory_status(db, memory_id) == "forgotten"
    await service.restore_transaction(db, row)
    assert await _memory_status(db, memory_id) == "active"
