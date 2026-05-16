from datetime import date

import pytest

from app.ai.tdee import (
    NEAT_MULTIPLIER,
    bmr_mifflin_st_jeor,
    daily_kcal_target,
)


def test_bmr_male_known():
    # 30y, 178cm, 75kg male: BMR = 10*75 + 6.25*178 - 5*30 + 5 = 1717.5
    assert bmr_mifflin_st_jeor(75.0, 178.0, 30, "male") == pytest.approx(1717.5, abs=0.5)


def test_bmr_female_known():
    # 30y, 165cm, 60kg: 10*60 + 6.25*165 - 5*30 - 161 = 1320.25
    assert bmr_mifflin_st_jeor(60.0, 165.0, 30, "female") == pytest.approx(1320.25, abs=0.5)


def test_bmr_other_average():
    male = bmr_mifflin_st_jeor(70, 170, 30, "male")
    female = bmr_mifflin_st_jeor(70, 170, 30, "female")
    assert bmr_mifflin_st_jeor(70, 170, 30, "other") == pytest.approx((male + female) / 2)


def test_neat_multiplier_is_sedentary():
    assert NEAT_MULTIPLIER == 1.2


def test_daily_target_maintenance_uses_bmr_x_neat():
    # No goal_weight: target = BMR * NEAT_MULTIPLIER
    target = daily_kcal_target(
        sex="male",
        height_cm=178,
        current_weight_kg=75,
        birth_year=1992,
        today=date(2026, 5, 15),
        goal_weight_kg=None,
    )
    age = 2026 - 1992
    expected = bmr_mifflin_st_jeor(75, 178, age, "male") * 1.2
    assert target == pytest.approx(expected, abs=1)


def test_daily_target_weight_loss_half_kg_per_week():
    # 0.5 kg/week -> 0.5 * 7700 / 7 ~= 550 daily deficit below BMR*NEAT
    target = daily_kcal_target(
        sex="male",
        height_cm=178,
        current_weight_kg=80,
        birth_year=1992,
        today=date(2026, 5, 15),
        goal_weight_kg=72,
    )
    age = 2026 - 1992
    base = bmr_mifflin_st_jeor(80, 178, age, "male") * 1.2
    assert target == pytest.approx(base - 550, abs=2)


def test_daily_target_weight_gain_half_kg_per_week():
    target = daily_kcal_target(
        sex="female",
        height_cm=165,
        current_weight_kg=55,
        birth_year=1995,
        today=date(2026, 5, 15),
        goal_weight_kg=60,
    )
    age = 2026 - 1995
    base = bmr_mifflin_st_jeor(55, 165, age, "female") * 1.2
    assert target == pytest.approx(base + 550, abs=2)


def test_daily_target_returns_none_when_profile_incomplete():
    assert (
        daily_kcal_target(
            sex=None,
            height_cm=178,
            current_weight_kg=75,
            birth_year=1992,
            today=date(2026, 5, 15),
            goal_weight_kg=None,
        )
        is None
    )


def test_daily_target_does_not_accept_activity_level_kwarg():
    # Sanity check: the parameter is gone. Passing it must raise TypeError.
    with pytest.raises(TypeError):
        daily_kcal_target(
            sex="male",
            height_cm=178,
            current_weight_kg=75,
            birth_year=1992,
            today=date(2026, 5, 15),
            goal_weight_kg=None,
            activity_level="moderate",
        )
