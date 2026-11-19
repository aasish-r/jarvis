"""Recurring payee detector (#524): the pure ``detect`` rules and the DB seam.

Pure tests build ``Charge`` rows by hand; seam tests go through
``service.recurring_payees`` with ``as_of`` passed in (no wall clock).
"""

from datetime import date

import pytest

from app.core.models import User
from app.domains.finance import recurring, service
from app.domains.finance.recurring import Charge

AS_OF = date(2026, 11, 19)


def _charge(
    on: date,
    minor: int,
    *,
    key="netflix",
    label="Netflix",
    direction="expense",
    head_id=None,
    wording="",
) -> Charge:
    return Charge(
        match_key=key,
        label=label,
        occurred_on=on,
        direction=direction,
        my_share_minor=minor,
        head_id=head_id,
        wording=wording or label,
    )


def _monthly(months: list[tuple[int, int]], minor, day=5, **kw) -> list[Charge]:
    return [_charge(date(y, m, day), minor, **kw) for y, m in months]


NOV_BACK = [(2026, 6), (2026, 7), (2026, 8), (2026, 9), (2026, 10), (2026, 11)]


def _series(months, amounts, *, day=3, **kw) -> list[Charge]:
    return [_charge(date(2026, m, day), a, **kw) for m, a in zip(months, amounts, strict=True)]


def _refund(on: date, minor: int) -> Charge:
    return _charge(on, minor, direction="refund")


AUG_TO_NOV = [8, 9, 10, 11]

# (charges, expected [(cadence, typical_minor)]); as_of is 2026-11-19 for every row.
CADENCE_TABLE = {
    "monthly: Netflix 6/6": (_monthly(NOV_BACK, 49_900), [("monthly", 49_900)]),
    "monthly: AWS ~Rs.30 swings inside the Rs.20 floor": (
        _series(AUG_TO_NOV, [2_400, 3_600, 3_000, 2_700]),
        [("monthly", 3_000)],
    ),
    "monthly: Google Cloud varying inside 25%": (
        _series(AUG_TO_NOV, [100_000, 118_000, 91_000, 109_000]),
        [("monthly", 109_000)],
    ),
    "monthly: current month not charged yet, 3 of 4": (
        _monthly([(2026, 8), (2026, 9), (2026, 10)], 49_900),
        [("monthly", 49_900)],
    ),
    "price change: typical follows the new price": (
        _series(AUG_TO_NOV, [49_900, 49_900, 64_900, 64_900]),
        [("monthly", 64_900)],
    ),
    "stopped: OpenAI monthly Mar-Sep, gone by Nov": (
        _monthly([(2026, m) for m in range(3, 10)], 199_900),
        [],
    ),
    "irregular: amounts far apart": (
        _series(AUG_TO_NOV, [10_000, 90_000, 20_000, 150_000]),
        [],
    ),
    "irregular: only 2 of the last 4 months": (_monthly([(2026, 9), (2026, 11)], 49_900), []),
    "irregular: frequent payee, 5 similar orders a month": (
        [
            _charge(date(2026, m, d), 35_000 + d * 100)
            for m in AUG_TO_NOV
            for d in (1, 5, 9, 13, 17)
        ],
        [],
    ),
    "yearly: two charges ~12 months apart": (
        [_charge(date(2025, 11, 30), 119_900), _charge(date(2026, 11, 18), 120_000)],
        [("yearly", 120_000)],
    ),
    "yearly: lapsed (latest over 395 days ago)": (
        [_charge(date(2024, 9, 1), 120_000), _charge(date(2025, 9, 1), 120_000)],
        [],
    ),
    "likely yearly: single 'Annual fee' charge": (
        [_charge(date(2026, 9, 1), 250_000, wording="HDFC Card Annual fee")],
        [("likely_yearly", 250_000)],
    ),
    "likely yearly: Head named Memberships": (
        [_charge(date(2026, 3, 1), 99_900, wording="Club Memberships")],
        [("likely_yearly", 99_900)],
    ),
    "single charge with no membership wording": ([_charge(date(2026, 9, 1), 250_000)], []),
    "single 'Annual fee' charge over 395 days old": (
        [_charge(date(2025, 6, 1), 250_000, wording="Annual fee")],
        [],
    ),
    "refunds netted: one refunded month, still 3 of 4": (
        _monthly(NOV_BACK[2:], 49_900) + [_refund(date(2026, 9, 9), 49_900)],
        [("monthly", 49_900)],
    ),
    "refunds netted: two refunded months, 2 of 4": (
        _monthly(NOV_BACK[2:], 49_900)
        + [_refund(date(2026, 9, 9), 49_900), _refund(date(2026, 10, 9), 49_900)],
        [],
    ),
    "refunds netted: a refunded double charge counts once": (
        _monthly(NOV_BACK[2:], 49_900)
        + [_charge(date(2026, 10, 6), 49_900), _refund(date(2026, 10, 7), 49_900)],
        [("monthly", 49_900)],
    ),
    "refunds netted: a refund with no earlier charge is ignored": (
        _monthly(NOV_BACK[2:], 49_900) + [_refund(date(2026, 7, 1), 49_900)],
        [("monthly", 49_900)],
    ),
}


@pytest.mark.parametrize(
    ("charges", "expected"), list(CADENCE_TABLE.values()), ids=list(CADENCE_TABLE)
)
def test_cadence_table(charges, expected):
    found = recurring.detect(charges, as_of=AS_OF)

    assert [(p.cadence, p.typical_minor) for p in found] == expected


def test_netflix_every_month_is_monthly():
    found = recurring.detect(_monthly(NOV_BACK, 49_900), as_of=AS_OF)

    assert len(found) == 1
    payee = found[0]
    assert payee.match_key == "netflix"
    assert payee.cadence == "monthly"
    assert payee.is_recurring is True
    assert payee.typical_minor == 49_900
    assert payee.last_charged_on == date(2026, 11, 5)
    assert payee.last_minor == 49_900
    assert payee.next_expected_on == date(2026, 12, 5)


def test_yearly_two_charges_a_year_apart():
    charges = [
        _charge(date(2025, 11, 30), 119_900, key="prime", label="Prime"),
        _charge(date(2026, 11, 18), 120_000, key="prime", label="Prime"),
    ]
    found = recurring.detect(charges, as_of=AS_OF)

    assert len(found) == 1
    assert found[0].cadence == "yearly"
    assert found[0].is_recurring is True
    assert found[0].typical_minor == 120_000
    assert found[0].next_expected_on == date(2027, 11, 18)


@pytest.mark.parametrize(
    "wording",
    ["Card Annual fee", "Annual plan", "Gym membership", "Policy RENEWAL", "Yearly subscription"],
)
def test_single_charge_with_annual_wording_is_likely_yearly(wording):
    charges = [_charge(date(2026, 9, 1), 250_000, key="hdfc", label="HDFC", wording=wording)]
    found = recurring.detect(charges, as_of=AS_OF)

    assert len(found) == 1
    assert found[0].cadence == "likely_yearly"
    assert found[0].is_recurring is False
    assert found[0].typical_minor == 250_000
    assert found[0].next_expected_on == date(2027, 9, 1)


def test_current_month_not_yet_charged_still_monthly_with_three_months():
    charges = _monthly([(2026, 8), (2026, 9), (2026, 10)], 49_900)
    found = recurring.detect(charges, as_of=AS_OF)
    assert [p.cadence for p in found] == ["monthly"]
    assert found[0].next_expected_on == date(2026, 11, 5)


def test_charges_after_as_of_are_ignored():
    charges = _monthly(NOV_BACK, 49_900) + [_charge(date(2026, 12, 5), 49_900)]
    found = recurring.detect(charges, as_of=AS_OF)
    assert found[0].last_charged_on == date(2026, 11, 5)
    assert recurring.detect(_monthly([(2026, 12)], 49_900), as_of=AS_OF) == []


def test_latest_charge_supplies_label_and_head():
    charges = [
        _charge(date(2026, 8, 5), 49_900, label="NETFLIX.COM", head_id="h1"),
        _charge(date(2026, 9, 5), 49_900, label="NETFLIX.COM", head_id="h1"),
        _charge(date(2026, 10, 5), 49_900, label="Netflix", head_id="h2"),
    ]
    found = recurring.detect(charges, as_of=AS_OF)
    assert (found[0].label, found[0].head_id) == ("Netflix", "h2")


def test_sorted_recurring_first_then_likely_yearly_by_amount():
    charges = (
        _monthly(NOV_BACK, 10_000, key="a", label="A")
        + _monthly(NOV_BACK, 90_000, key="b", label="B")
        + [_charge(date(2026, 5, 1), 999_900, key="c", label="C", wording="Annual fee")]
        + [
            _charge(date(2025, 11, 25), 5_000_000, key="y", label="Y"),
            _charge(date(2026, 11, 19), 5_000_000, key="y", label="Y"),
        ]
    )
    found = recurring.detect(charges, as_of=AS_OF)
    assert [(p.match_key, p.cadence) for p in found] == [
        ("b", "monthly"),
        ("a", "monthly"),
        ("y", "yearly"),
        ("c", "likely_yearly"),
    ]


# --- DB seam ------------------------------------------------------------------


async def _expense(db, user_id, on: date, minor=49_900, **kw):
    data = {
        "occurred_on": on,
        "amount_minor": minor,
        "my_share_minor": minor,
        "direction": "expense",
        "merchant": "Netflix",
    }
    data.update(kw)
    return await service.create_transaction(db, user_id, data)


async def _six_months(db, user_id, **kw):
    for y, m in NOV_BACK:
        await _expense(db, user_id, date(y, m, 5), **kw)


async def test_seam_detects_monthly_payee(db, sample_user):
    await _six_months(db, sample_user.id)

    found = await service.recurring_payees(db, sample_user.id, as_of=AS_OF)

    assert [(p.match_key, p.cadence, p.typical_minor) for p in found] == [
        ("netflix", "monthly", 49_900)
    ]
    assert found[0].next_expected_on == date(2026, 12, 5)


async def test_seam_is_owner_scoped(db, sample_user):
    other = User(email="other-recurring@e.com", password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    await _six_months(db, other.id)
    await _expense(db, sample_user.id, date(2026, 11, 5))

    assert await service.recurring_payees(db, sample_user.id, as_of=AS_OF) == []
    assert len(await service.recurring_payees(db, other.id, as_of=AS_OF)) == 1


async def test_seam_needs_review_does_not_make_up_the_months(db, sample_user):
    await _expense(db, sample_user.id, date(2026, 10, 5))
    await _expense(db, sample_user.id, date(2026, 11, 5))
    await _expense(db, sample_user.id, date(2026, 9, 5), status="needs_review")

    assert await service.recurring_payees(db, sample_user.id, as_of=AS_OF) == []


async def test_seam_excludes_soft_deleted_rows(db, sample_user):
    await _expense(db, sample_user.id, date(2026, 10, 5))
    await _expense(db, sample_user.id, date(2026, 11, 5))
    gone = await _expense(db, sample_user.id, date(2026, 9, 5))
    from datetime import datetime

    gone.deleted_at = datetime(2026, 9, 6)
    await db.flush()

    assert await service.recurring_payees(db, sample_user.id, as_of=AS_OF) == []


async def test_seam_nets_real_refunds(db, sample_user):
    for y, m in NOV_BACK[2:]:
        await _expense(db, sample_user.id, date(y, m, 5))
    await _expense(db, sample_user.id, date(2026, 9, 9), direction="refund")
    assert len(await service.recurring_payees(db, sample_user.id, as_of=AS_OF)) == 1

    await _expense(db, sample_user.id, date(2026, 10, 9), direction="refund")
    assert await service.recurring_payees(db, sample_user.id, as_of=AS_OF) == []


async def test_seam_joins_spellings_of_one_payee(db, sample_user):
    spellings = ["RAZ*Netflix", "Netflix Pvt Ltd", "Netflix"]
    for (y, m), spelling in zip(NOV_BACK[3:], spellings, strict=True):
        await _expense(db, sample_user.id, date(y, m, 5), merchant=spelling)

    found = await service.recurring_payees(db, sample_user.id, as_of=AS_OF)

    assert [(p.match_key, p.cadence) for p in found] == [("netflix", "monthly")]
    assert found[0].label == "Netflix"


async def test_seam_counterparty_wins_over_merchant(db, sample_user):
    for y, m in NOV_BACK[3:]:
        await _expense(db, sample_user.id, date(y, m, 5), merchant="Paytm", counterparty="Netflix")

    found = await service.recurring_payees(db, sample_user.id, as_of=AS_OF)
    assert [p.match_key for p in found] == ["netflix"]


async def test_seam_skips_rows_without_a_payee_key(db, sample_user):
    for y, m in NOV_BACK[3:]:
        await _expense(db, sample_user.id, date(y, m, 5), merchant=None)

    assert await service.recurring_payees(db, sample_user.id, as_of=AS_OF) == []


async def test_seam_ignores_non_spending_rows(db, sample_user):
    for y, m in NOV_BACK[3:]:
        await _expense(db, sample_user.id, date(y, m, 5), direction="income")

    assert await service.recurring_payees(db, sample_user.id, as_of=AS_OF) == []


async def test_seam_head_name_gives_likely_yearly(db, sample_user):
    await _expense(
        db, sample_user.id, date(2026, 6, 1), minor=300_000, merchant="Cult", head="Memberships"
    )

    found = await service.recurring_payees(db, sample_user.id, as_of=AS_OF)

    assert [(p.match_key, p.cadence, p.is_recurring) for p in found] == [
        ("cult", "likely_yearly", False)
    ]
    assert found[0].head_id is not None


async def test_seam_one_off_rows_still_count(db, sample_user):
    await _six_months(db, sample_user.id, one_off=True)
    assert len(await service.recurring_payees(db, sample_user.id, as_of=AS_OF)) == 1


async def test_seam_defaults_as_of_to_the_user_clock(db, sample_user, monkeypatch):
    async def fake_today(db, user_id):
        return AS_OF

    monkeypatch.setattr(service, "today", fake_today)
    await _six_months(db, sample_user.id)

    assert len(await service.recurring_payees(db, sample_user.id)) == 1
