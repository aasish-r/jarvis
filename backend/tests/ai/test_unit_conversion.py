import pytest

from app.ai.unit_conversion import to_grams


@pytest.mark.parametrize(
    "qty,unit,hint,expected",
    [
        (200, "g", None, 200),
        (250, "ml", None, 250),
        (1, "tbsp", "oil", 14),
        (1, "tbsp", None, 15),
        (2, "tsp", None, 10),
        (1, "cup", "rice_cooked", 195),
        (1, "cup", "dal_cooked", 200),
        (0.5, "cup", None, 120),
        (1, "bowl", None, 250),
        (1, "piece", "onion", 110),
        (2, "piece", "tomato", 180),
        (1, "piece", "egg", 50),
        (3, "piece", "roti", 120),
        (2, "slice", "bread", 56),
    ],
)
def test_known_conversions(qty, unit, hint, expected):
    assert to_grams(qty, unit, hint, fallback_serving_g=None) == expected


def test_unknown_unit_falls_back_to_serving_weight():
    assert to_grams(1, "scoop", None, fallback_serving_g=30) == 30


def test_unknown_unit_no_fallback_returns_none():
    assert to_grams(1, "scoop", None, fallback_serving_g=None) is None
