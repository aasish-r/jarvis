"""Mifflin-St Jeor BMR + TDEE + daily kcal target."""

from datetime import date

ACTIVITY_MULTIPLIERS = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
    "very_active": 1.9,
}

# 7700 kcal ~= 1 kg body fat. Pace fixed at 0.5 kg/week (per spec v1).
KCAL_PER_KG_FAT = 7700
DEFAULT_PACE_KG_PER_WEEK = 0.5


def bmr_mifflin_st_jeor(weight_kg: float, height_cm: float, age_years: int, sex: str) -> float:
    if sex == "male":
        return 10 * weight_kg + 6.25 * height_cm - 5 * age_years + 5
    if sex == "female":
        return 10 * weight_kg + 6.25 * height_cm - 5 * age_years - 161
    # "other" -> average of male/female
    male = 10 * weight_kg + 6.25 * height_cm - 5 * age_years + 5
    female = 10 * weight_kg + 6.25 * height_cm - 5 * age_years - 161
    return (male + female) / 2


def tdee(
    weight_kg: float, height_cm: float, age_years: int, sex: str, activity_level: str
) -> float:
    return (
        bmr_mifflin_st_jeor(weight_kg, height_cm, age_years, sex)
        * ACTIVITY_MULTIPLIERS[activity_level]
    )


def daily_kcal_target(
    *,
    sex: str | None,
    height_cm: float | None,
    current_weight_kg: float | None,
    birth_year: int | None,
    today: date,
    activity_level: str | None,
    goal_weight_kg: float | None,
) -> float | None:
    """Returns daily kcal target. None if any required field missing."""
    if not (sex and height_cm and current_weight_kg and birth_year and activity_level):
        return None
    age_years = today.year - birth_year
    base = tdee(current_weight_kg, height_cm, age_years, sex, activity_level)
    if goal_weight_kg is None or abs(goal_weight_kg - current_weight_kg) < 0.1:
        return base
    daily_delta = DEFAULT_PACE_KG_PER_WEEK * KCAL_PER_KG_FAT / 7
    if goal_weight_kg < current_weight_kg:
        return base - daily_delta  # weight loss
    return base + daily_delta  # weight gain
