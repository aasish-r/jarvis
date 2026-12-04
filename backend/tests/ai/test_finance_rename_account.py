"""#563 AC5: "call ••6148 my Millennia card" renames that card, with Undo."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import RenameAccountInput
from app.domains.finance import service
from app.domains.suggestions.models import Suggestion

DAY = date(2026, 12, 4)


def _capability(name: str):
    capability = build_default_registry().get(name)
    assert capability is not None, name
    return capability


async def _card(db, user_id, last4, *, name=None, bank="HDFC Bank", **extra):
    return await service.create_account(
        db,
        user_id,
        {
            "kind": "credit_card",
            "name": name or f"{bank} Credit Card",
            "institution": bank,
            "last4": last4,
            **extra,
        },
    )


async def _pending_items(db, user_id):
    rows = await db.execute(
        select(Suggestion).where(
            Suggestion.user_id == user_id,
            Suggestion.type == "card_name",
            Suggestion.status == "pending",
        )
    )
    return list(rows.scalars().all())


async def _rename(db, user_id, account, name):
    context = CapabilityContext(db=db, user_id=user_id, today=DAY)
    return await _capability("finance.rename_account").run(
        context, RenameAccountInput(account=account, name=name)
    )


async def _undo(db, user_id, result):
    context = CapabilityContext(db=db, user_id=user_id, today=DAY)
    undo = _capability(result.undo.capability)
    assert undo.hidden
    await undo.run(context, undo.input_schema.model_validate(result.undo.params))


async def test_the_assistant_renames_a_card_by_its_last_four_and_undo_restores_it(db, sample_user):
    uid = sample_user.id
    card = await _card(db, uid, "6148")
    other = await _card(db, uid, "9649")
    assert len(await _pending_items(db, uid)) == 2

    result = await _rename(db, uid, "••6148", "Millennia")

    await db.refresh(card)
    await db.refresh(other)
    assert card.name == "Millennia"
    assert other.name == "HDFC Bank Credit Card"
    assert result.output["summary"] == "Renamed HDFC Bank Credit Card ••6148 to Millennia ••6148."
    assert result.output["account_id"] == card.id
    assert result.undo.capability == "finance.restore_account_name"
    # The bell's question about this card resolved itself.
    assert [item.parsed_data["account_id"] for item in await _pending_items(db, uid)] == [other.id]

    await _undo(db, uid, result)

    await db.refresh(card)
    assert card.name == "HDFC Bank Credit Card"


@pytest.mark.parametrize("ref", ["6148", "xx6148", "**6148", "millennia", "Millennia"])
async def test_an_account_is_matched_by_digits_or_name(db, sample_user, ref):
    uid = sample_user.id
    card = await _card(db, uid, "6148", name="Millennia")
    await _card(db, uid, "9649", name="Regalia Gold")

    await _rename(db, uid, ref, "HDFC Millennia")

    await db.refresh(card)
    assert card.name == "HDFC Millennia"


async def test_an_ambiguous_match_asks_which_and_changes_nothing(db, sample_user):
    uid = sample_user.id
    first = await _card(db, uid, "6148")
    second = await _card(db, uid, "9649")

    with pytest.raises(ValueError) as error:
        await _rename(db, uid, "HDFC Bank Credit Card", "Millennia")

    message = str(error.value)
    assert "more than one" in message
    assert "HDFC Bank Credit Card ••6148" in message
    assert "HDFC Bank Credit Card ••9649" in message
    await db.refresh(first)
    await db.refresh(second)
    assert {first.name, second.name} == {"HDFC Bank Credit Card"}


async def test_an_unknown_account_names_the_choices(db, sample_user):
    uid = sample_user.id
    await _card(db, uid, "6148")

    with pytest.raises(ValueError) as error:
        await _rename(db, uid, "1234", "Millennia")

    assert "No account matches '1234'" in str(error.value)
    assert "HDFC Bank Credit Card ••6148" in str(error.value)


async def test_an_archived_account_is_never_renamed(db, sample_user):
    uid = sample_user.id
    card = await _card(db, uid, "6148")
    await service.update_account(db, uid, card, {"is_archived": True})

    with pytest.raises(ValueError):
        await _rename(db, uid, "6148", "Millennia")

    await db.refresh(card)
    assert card.name == "HDFC Bank Credit Card"


async def test_a_rename_confirms_a_discovered_account_and_undo_puts_back_only_the_name(
    db, sample_user
):
    uid = sample_user.id
    card = await _card(db, uid, "6148", discovered=True)

    result = await _rename(db, uid, "6148", "Millennia")
    await db.refresh(card)
    assert card.discovered is False  # an owner's rename confirms it, as on Money

    await _undo(db, uid, result)
    await db.refresh(card)
    assert card.name == "HDFC Bank Credit Card"
    assert card.discovered is False
