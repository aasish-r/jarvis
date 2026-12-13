"""finance.annotate_transactions (#574): tell Jarvis what payments were."""

from datetime import date, timedelta

import pytest

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.capabilities.finance_annotate import AnnotateInput
from app.core.time import today as local_today
from app.domains.finance import service
from app.domains.finance.models import FinanceTransaction

SAT = date(2026, 12, 12)
SUN = date(2026, 12, 13)


def _capability(name):
    capability = build_default_registry().get(name)
    assert capability is not None, name
    return capability


def _context(db, user):
    return CapabilityContext(db=db, user_id=user.id, today=SUN)


async def _row(db, user, merchant, day=SAT, amount=50_000, **extra):
    return await service.create_transaction(
        db,
        user.id,
        {"amount_minor": amount, "occurred_on": day, "merchant": merchant, **extra},
    )


async def _undo(context, result):
    undo = _capability(result.undo.capability)
    return await undo.run(context, undo.input_schema.model_validate(result.undo.params))


def test_registered_as_a_visible_write_with_a_hidden_undo():
    registry = build_default_registry()
    assert registry.get("finance.annotate_transactions").permission_scope is PermissionScope.write
    assert registry.get("finance.annotate_transactions").hidden is False
    assert registry.get("finance.restore_transactions").hidden is True


async def test_party_tags_that_days_payments_and_one_undo_restores_them(db, sample_user):
    context = _context(db, sample_user)
    swiggy = await _row(db, sample_user, "Swiggy")
    bigbasket = await _row(db, sample_user, "BigBasket", tags=["groceries"])
    other_day = await _row(db, sample_user, "Zomato", day=SUN)

    result = await _capability("finance.annotate_transactions").run(
        context,
        AnnotateInput(date_from=SAT, field="tag", value="Party", time_of_day="evening"),
    )

    assert result.output["field"] == "Tag"
    assert result.output["count"] == 2
    assert {row["title"] for row in result.output["rows"]} == {"Swiggy", "BigBasket"}
    assert result.output["rows"][0]["amount_label"].startswith("₹")
    assert "no time of day" in result.output["statement"]
    await db.refresh(swiggy)
    await db.refresh(bigbasket)
    await db.refresh(other_day)
    assert swiggy.tags == ["party"]
    assert bigbasket.tags == ["groceries", "party"]
    assert not other_day.tags

    undone = await _undo(context, result)
    assert undone.output["rows_restored"] == 2
    await db.refresh(swiggy)
    await db.refresh(bigbasket)
    assert not swiggy.tags
    assert bigbasket.tags == ["groceries"]


async def test_named_rows_only_and_excluded_rows_are_left_alone(db, sample_user):
    context = _context(db, sample_user)
    swiggy = await _row(db, sample_user, "Swiggy")
    uber = await _row(db, sample_user, "Uber")
    swiggy2 = await _row(db, sample_user, "Swiggy Instamart")

    result = await _capability("finance.annotate_transactions").run(
        context,
        AnnotateInput(
            date_from=SAT,
            merchants=["swiggy"],
            exclude_ids=[swiggy2.id],
            field="comment",
            value="for dad",
        ),
    )

    assert result.output["field"] == "Comment"
    assert result.output["count"] == 1
    for row in (swiggy, uber, swiggy2):
        await db.refresh(row)
    assert swiggy.note == "for dad"
    assert uber.note is None and swiggy2.note is None


async def test_head_is_set_and_restored_unless_edited_since(db, sample_user):
    context = _context(db, sample_user)
    await service.ensure_default_heads(db, sample_user.id)
    first = await _row(db, sample_user, "Toit", head="Shopping")
    second = await _row(db, sample_user, "Social")

    result = await _capability("finance.annotate_transactions").run(
        context, AnnotateInput(date_from=SAT, field="head", value="Dining")
    )
    dining = await service.resolve_head(db, sample_user.id, name="Dining", create=False)
    await db.refresh(first)
    await db.refresh(second)
    assert first.head_id == dining.id and second.head_id == dining.id

    # The owner changes one row afterwards: undo keeps their newer choice.
    await service.update_transaction(db, sample_user.id, second, {"head": "Shopping"})
    undone = await _undo(context, result)
    assert undone.output["rows_restored"] == 1 and undone.output["rows_kept"] == 1
    await db.refresh(second)
    assert second.head_id != dining.id


async def test_nothing_matched_writes_nothing_and_offers_no_undo(db, sample_user):
    result = await _capability("finance.annotate_transactions").run(
        _context(db, sample_user), AnnotateInput(date_from=SAT, field="tag", value="party")
    )
    assert result.output["count"] == 0
    assert result.undo is None


async def test_unknown_head_is_refused(db, sample_user):
    await _row(db, sample_user, "Toit")
    with pytest.raises(ValueError, match="not found"):
        await _capability("finance.annotate_transactions").run(
            _context(db, sample_user),
            AnnotateInput(date_from=SAT, field="head", value="Nonexistent"),
        )


async def test_rows_waiting_on_a_question_are_skipped(db, sample_user):
    row = await _row(db, sample_user, "Mystery")
    row.status = "needs_review"
    await db.flush()
    result = await _capability("finance.annotate_transactions").run(
        _context(db, sample_user), AnnotateInput(date_from=SAT, field="tag", value="party")
    )
    assert result.output["count"] == 0 and result.output["skipped"] == 1


# --- the one-occasion card ---------------------------------------------------

PASSWORD = "correct-horse-battery"  # pragma: allowlist secret


async def _auth(client, email):
    response = await client.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "name": "O"}
    )
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


async def test_occasion_card_needs_five_untagged_payments_and_remembers_not_together(db, client):
    headers, uid = await _auth(client, "occasion@example.com")
    day = await local_today(db, uid) - timedelta(days=1)
    for index in range(5):
        await service.create_transaction(
            db, uid, {"amount_minor": 10_000, "occurred_on": day, "merchant": f"Shop {index}"}
        )
    await service.create_transaction(
        db, uid, {"amount_minor": 10_000, "occurred_on": day - timedelta(days=1), "merchant": "x"}
    )
    await db.commit()

    cards = (await client.get("/api/finance/occasions", headers=headers)).json()
    assert [card["day"] for card in cards] == [day.isoformat()]
    assert cards[0]["count"] == 5
    assert cards[0]["question"].startswith("5 payments on ")
    assert cards[0]["reference"].startswith("5 payments · ")

    put = await client.put(f"/api/finance/occasions/{day}/dismissed", headers=headers)
    assert put.status_code == 204
    assert (await client.get("/api/finance/occasions", headers=headers)).json() == []

    await client.delete(f"/api/finance/occasions/{day}/dismissed", headers=headers)
    assert len((await client.get("/api/finance/occasions", headers=headers)).json()) == 1


async def test_tagging_the_day_clears_its_occasion_card(db, client):
    headers, uid = await _auth(client, "occasion2@example.com")
    day = await local_today(db, uid) - timedelta(days=1)
    rows = [
        await service.create_transaction(
            db, uid, {"amount_minor": 10_000, "occurred_on": day, "merchant": f"S{i}"}
        )
        for i in range(5)
    ]
    for row in rows[:1]:
        await service.update_transaction(db, uid, row, {"tags": ["party"]})
    await db.commit()
    assert (await client.get("/api/finance/occasions", headers=headers)).json() == []
    assert isinstance(rows[0], FinanceTransaction)
