"""Mifflin-St Jeor BMR + NEAT-based daily kcal target.

Workout calories are NOT credited into the target — the target represents
the eating ceiling for a sedentary day. Logged workouts surface separately
in the deficit chart (see backend/app/domains/fitness/charts.py:deficit_chart).
"""

from datetime import date

# Sedentary NEAT multiplier — covers non-exercise activity thermogenesis only.
# Logged workouts are credited separately (see deficit chart) so adding an
# activity multiplier here would double-count them.
NEAT_MULTIPLIER = 1.2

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


def daily_kcal_target(
    *,
    sex: str | None,
    height_cm: float | None,
    current_weight_kg: float | None,
    birth_year: int | None,
    today: date,
    goal_weight_kg: float | None,
) -> float | None:
    """Returns daily kcal target. None if any required field missing."""
    if not (sex and height_cm and current_weight_kg and birth_year):
        return None
    age_years = today.year - birth_year
    base = bmr_mifflin_st_jeor(current_weight_kg, height_cm, age_years, sex) * NEAT_MULTIPLIER
    if goal_weight_kg is None or abs(goal_weight_kg - current_weight_kg) < 0.1:
        return base
    daily_delta = DEFAULT_PACE_KG_PER_WEEK * KCAL_PER_KG_FAT / 7
    if goal_weight_kg < current_weight_kg:
        return base - daily_delta
    return base + daily_delta
