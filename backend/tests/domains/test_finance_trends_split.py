"""Trends split into Recurring / Everyday / One-off per month (#517)."""

from datetime import date

from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext
from app.ai.capabilities.finance import SummaryInput
from app.domains.finance import service

AS_OF = date(2026, 11, 19)
# Aug..Nov: four months, so a monthly payee is recurring in Oct and Nov
# (three of the last four) but not yet in Aug or Sep.
MONTHS = [(2026, 8), (2026, 9), (2026, 10), (2026, 11)]


async def _spend(db, user_id, on: date, minor: int, **kw):
    data = {
        "occurred_on": on,
        "amount_minor": minor,
        "my_share_minor": minor,
        "direction": "expense",
        "merchant": "Corner Cafe",
    }
    data.update(kw)
    return await service.create_transaction(db, user_id, data)


async def _netflix(db, user_id, months=MONTHS, **kw):
    for y, m in months:
        await _spend(db, user_id, date(y, m, 5), 49_900, merchant="Netflix", **kw)


async def test_split_sums_to_total_each_month(db, sample_user):
    await _netflix(db, sample_user.id)
    await _spend(db, sample_user.id, date(2026, 11, 7), 20_000)
    await _spend(db, sample_user.id, date(2026, 11, 9), 150_000, one_off=True, merchant="Sofa")
    await _spend(db, sample_user.id, date(2026, 10, 9), 5_000, direction="refund")

    trends = await service.trends(db, sample_user.id, months=4, as_of=AS_OF)

    for month in trends.total:
        assert (
            month.recurring_minor + month.everyday_minor + month.one_off_minor == month.total_minor
        )
    nov = trends.total[-1]
    assert (nov.recurring_minor, nov.everyday_minor, nov.one_off_minor) == (
        49_900,
        20_000,
        150_000,
    )
    assert trends.current_month_recurring_minor == 49_900
    assert trends.current_month_everyday_minor == 20_000
    assert trends.current_month_one_off_minor == 150_000
    assert trends.current_month_total_minor == 219_900


async def test_a_payee_is_recurring_only_from_the_month_it_qualifies(db, sample_user):
    await _netflix(db, sample_user.id)

    trends = await service.trends(db, sample_user.id, months=4, as_of=AS_OF)

    assert [m.recurring_minor for m in trends.total] == [0, 0, 49_900, 49_900]
    assert [m.everyday_minor for m in trends.total] == [49_900, 49_900, 0, 0]


async def test_one_off_flag_wins_over_recurring(db, sample_user):
    await _netflix(db, sample_user.id)
    await _spend(db, sample_user.id, date(2026, 11, 6), 10_000, merchant="Netflix", one_off=True)

    nov = (await service.trends(db, sample_user.id, months=1, as_of=AS_OF)).total[0]

    assert (nov.recurring_minor, nov.one_off_minor) == (49_900, 10_000)
    assert nov.everyday_minor == 0


async def test_likely_yearly_is_not_recurring(db, sample_user):
    await _spend(
        db, sample_user.id, date(2026, 11, 3), 99_900, merchant="Gym", title="Annual membership"
    )
    found = await service.recurring_payees(db, sample_user.id, as_of=AS_OF)
    assert [p.cadence for p in found] == ["likely_yearly"]

    nov = (await service.trends(db, sample_user.id, months=1, as_of=AS_OF)).total[0]

    assert nov.recurring_minor == 0
    assert nov.everyday_minor == 99_900


async def test_yearly_payee_is_recurring(db, sample_user):
    await _spend(db, sample_user.id, date(2025, 11, 3), 120_000, merchant="Prime")
    await _spend(db, sample_user.id, date(2026, 11, 3), 120_000, merchant="Prime")

    nov = (await service.trends(db, sample_user.id, months=1, as_of=AS_OF)).total[0]

    assert (nov.recurring_minor, nov.everyday_minor) == (120_000, 0)


async def test_filter_narrows_rows_but_not_the_detector_history(db, sample_user):
    await _netflix(db, sample_user.id)
    await _spend(db, sample_user.id, date(2026, 11, 7), 20_000, tags=["dining"])

    trends = await service.trends(db, sample_user.id, months=4, as_of=AS_OF, tag="dining")

    nov = trends.total[-1]
    assert (nov.total_minor, nov.everyday_minor, nov.recurring_minor) == (20_000, 20_000, 0)


async def test_filtered_view_still_sees_recurring_from_full_history(db, sample_user):
    await _netflix(db, sample_user.id, tags=["video"])

    trends = await service.trends(db, sample_user.id, months=4, as_of=AS_OF, tag="video")

    assert [m.recurring_minor for m in trends.total] == [0, 0, 49_900, 49_900]


async def test_probably_spending_stays_outside_the_split(db, sample_user):
    await _netflix(db, sample_user.id)

    trends = await service.trends(db, sample_user.id, months=4, as_of=AS_OF)

    assert all(m.probably_spending_minor == 0 for m in trends.total)
    for month in trends.total:
        assert (
            month.recurring_minor + month.everyday_minor + month.one_off_minor == month.total_minor
        )


async def test_summary_capability_filters_the_trends_view(db, sample_user):
    uid = sample_user.id
    dining = await service.resolve_head(db, uid, name="Dining")
    await _spend(db, uid, date(2026, 11, 7), 20_000, head_id=dining.id)
    await _spend(db, uid, date(2026, 11, 8), 77_000, merchant="Other")
    await db.commit()
    capability = build_default_registry().get("finance.summary")
    context = CapabilityContext(db=db, user_id=uid, today=AS_OF)

    result = await capability.run(
        context, SummaryInput(as_of=AS_OF, head="Dining", months=3, direction="expense")
    )

    (trends_view,) = [v for v in result.views if v.component_id == "finance.trends"]
    params = trends_view.params
    assert len(params["total"]) == 3
    assert params["current_month_total_minor"] == 20_000
    assert params["current_month_everyday_minor"] == 20_000
    assert params["filter_label"] == "Dining · expense · last 3 months"


async def test_by_head_rows_carry_their_recurring_part(db, sample_user):
    uid = sample_user.id
    fun = await service.resolve_head(db, uid, name="Fun")
    await _netflix(db, uid, head_id=fun.id)
    await _spend(db, uid, date(2026, 11, 7), 20_000, head_id=fun.id)

    trends = await service.trends(db, uid, months=4, as_of=AS_OF)

    (row,) = [h for h in trends.by_head if h.head_id == fun.id]
    assert (row.total_minor, row.recurring_minor) == (69_900, 49_900)
