from datetime import date

import pytest

from app.ai.tdee import (
    ACTIVITY_MULTIPLIERS,
    bmr_mifflin_st_jeor,
    daily_kcal_target,
    tdee,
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


def test_tdee_moderate():
    # BMR 1717.5 * 1.55 ~= 2662
    assert tdee(75, 178, 30, "male", "moderate") == pytest.approx(1717.5 * 1.55, abs=1)


def test_daily_target_weight_loss_half_kg_per_week():
    # 0.5 kg/week -> 0.5 * 7700 / 7 ~= 550 daily deficit
    target = daily_kcal_target(
        sex="male",
        height_cm=178,
        current_weight_kg=80,
        birth_year=1992,
        today=date(2026, 5, 15),
        activity_level="moderate",
        goal_weight_kg=72,
    )
    assumed_tdee = tdee(80, 178, 34, "male", "moderate")
    assert target == pytest.approx(assumed_tdee - 550, abs=2)


def test_daily_target_maintenance_when_no_goal():
    target = daily_kcal_target(
        sex="male",
        height_cm=178,
        current_weight_kg=75,
        birth_year=1992,
        today=date(2026, 5, 15),
        activity_level="moderate",
        goal_weight_kg=None,
    )
    assert target == pytest.approx(tdee(75, 178, 34, "male", "moderate"), abs=1)


def test_daily_target_returns_none_when_profile_incomplete():
    assert (
        daily_kcal_target(
            sex=None,
            height_cm=178,
            current_weight_kg=75,
            birth_year=1992,
            today=date(2026, 5, 15),
            activity_level="moderate",
            goal_weight_kg=None,
        )
        is None
    )


def test_activity_multipliers_complete():
    assert set(ACTIVITY_MULTIPLIERS) == {"sedentary", "light", "moderate", "active", "very_active"}
