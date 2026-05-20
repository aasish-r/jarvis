"""Coverage for SPEC-3: meal portion grammar in extraction_prompt."""

from datetime import date

from app.ai.prompts import extraction_prompt


def _meal_prompt() -> str:
    sys, _ = extraction_prompt(
        "test journal",
        {"has_nutrition": True},
        [],
        today=date(2026, 5, 20),
    )
    return sys


def test_extraction_prompt_documents_explicit_grams_portion():
    s = _meal_prompt()
    assert "Portion phrases" in s
    assert "consumed_g" in s
    # Cardinal example must be in the prompt verbatim
    assert "made salad with 200g paneer" in s


def test_extraction_prompt_documents_named_fraction_portion():
    s = _meal_prompt()
    assert "half of" in s.lower()
    # Fractional cue field is named so enrichment can read it
    assert "consumed_fraction" in s


def test_extraction_prompt_documents_two_number_form():
    s = _meal_prompt()
    assert "ate Yg from a Zg" in s


def test_extraction_prompt_forbids_llm_setting_prepared_total_g():
    s = _meal_prompt()
    assert "prepared_total_g is NEVER populated by you" in s


def test_extraction_prompt_preserves_existing_meal_rules():
    # Regression: the new portion block must not have removed earlier rules.
    s = _meal_prompt()
    assert "Never fabricate" in s
    assert "food_hint" in s
    assert "kcal_user_declared" in s
    assert "grams_per_unit" in s
