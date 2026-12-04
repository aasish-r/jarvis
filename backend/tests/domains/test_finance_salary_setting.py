"""The salary "after salary" adds (#558): learned from balance notices, or told.

A learned salary follows the newest payday; the owner's own figure wins until a
later payday's rise is seen; ``finance.set_salary`` states it and undo puts the
earlier one back exactly.
"""

from datetime import date

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import SetSalaryInput
from app.domains.finance import salary, service

DAY = date(2026, 12, 4)


def _capability(name: str):
    capability = build_default_registry().get(name)
    assert capability is not None, name
    return capability


async def test_no_salary_until_one_is_seen_and_a_read_creates_no_settings(db, sample_user):
    assert await salary.current(db, sample_user.id) is None
    settings = await service.get_settings(db, sample_user.id)
    assert settings.id is None  # still the unsaved defaults row


async def test_a_learned_salary_follows_the_newest_payday(db, sample_user):
    uid = sample_user.id
    assert await salary.record(
        db, uid, amount_minor=24_700_000, seen_on=date(2026, 11, 27), stated=False
    )
    # The backfill meets an older rise afterwards: it never wins.
    assert not await salary.record(
        db, uid, amount_minor=25_000_000, seen_on=date(2026, 10, 29), stated=False
    )
    assert await salary.current(db, uid) == salary.Salary(
        24_700_000, date(2026, 11, 27), stated=False
    )
    assert await salary.record(
        db, uid, amount_minor=24_800_000, seen_on=date(2026, 12, 29), stated=False
    )
    assert (await salary.current(db, uid)).amount_minor == 24_800_000


async def test_a_stated_salary_wins_until_a_later_payday_is_seen(db, sample_user):
    uid = sample_user.id
    await salary.record(db, uid, amount_minor=24_700_000, seen_on=date(2026, 11, 27), stated=False)
    assert await salary.record(db, uid, amount_minor=25_000_000, seen_on=DAY, stated=True)
    # A rise that landed before the owner spoke (e.g. read again by a backfill) loses.
    assert not await salary.record(
        db, uid, amount_minor=24_700_000, seen_on=date(2026, 11, 27), stated=False
    )
    assert (await salary.current(db, uid)).stated is True
    # The next payday's rise replaces the owner's figure.
    assert await salary.record(
        db, uid, amount_minor=26_000_000, seen_on=date(2026, 12, 29), stated=False
    )
    assert await salary.current(db, uid) == salary.Salary(
        26_000_000, date(2026, 12, 29), stated=False
    )


async def test_the_assistant_states_the_salary_and_undo_puts_the_learned_one_back(db, sample_user):
    uid = sample_user.id
    learned = salary.Salary(24_700_000, date(2026, 11, 27), stated=False)
    await salary.record(
        db, uid, amount_minor=learned.amount_minor, seen_on=learned.seen_on, stated=False
    )
    context = CapabilityContext(db=db, user_id=uid, today=DAY)

    result = await _capability("finance.set_salary").run(context, SetSalaryInput(amount=250000))
    assert result.output["salary_minor"] == 25_000_000
    assert result.output["summary"].startswith("Salary set to ₹2,50,000")
    assert [view.component_id for view in result.views] == ["finance.overview"]
    assert await salary.current(db, uid) == salary.Salary(25_000_000, DAY, stated=True)

    undo = _capability(result.undo.capability)
    await undo.run(context, undo.input_schema.model_validate(result.undo.params))
    assert await salary.current(db, uid) == learned


async def test_undoing_the_first_salary_clears_it(db, sample_user):
    context = CapabilityContext(db=db, user_id=sample_user.id, today=DAY)
    result = await _capability("finance.set_salary").run(context, SetSalaryInput(amount=250000))
    undo = _capability(result.undo.capability)
    await undo.run(context, undo.input_schema.model_validate(result.undo.params))
    assert await salary.current(db, sample_user.id) is None
