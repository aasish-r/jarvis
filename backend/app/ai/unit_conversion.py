"""Unit -> grams conversion table (qty, unit, food_hint) -> grams."""

from collections.abc import Callable

UNIT_TO_GRAMS: dict[tuple[str, str | None], Callable[[float], float]] = {
    ("g", None): lambda qty: qty,
    ("ml", None): lambda qty: qty,  # 1g/ml assumption
    ("tbsp", "oil"): lambda qty: qty * 14,
    ("tbsp", None): lambda qty: qty * 15,
    ("tsp", None): lambda qty: qty * 5,
    ("cup", "rice_cooked"): lambda qty: qty * 195,
    ("cup", "dal_cooked"): lambda qty: qty * 200,
    ("cup", None): lambda qty: qty * 240,
    ("bowl", None): lambda qty: qty * 250,
    ("piece", "onion"): lambda qty: qty * 110,
    ("piece", "tomato"): lambda qty: qty * 90,
    ("piece", "egg"): lambda qty: qty * 50,
    ("piece", "roti"): lambda qty: qty * 40,
    ("slice", "bread"): lambda qty: qty * 28,
}


def to_grams(
    qty: float,
    unit: str,
    food_hint: str | None,
    fallback_serving_g: float | None,
) -> float | None:
    """Convert (qty, unit, food_hint) to grams. Returns None if unresolvable."""
    fn = UNIT_TO_GRAMS.get((unit, food_hint)) or UNIT_TO_GRAMS.get((unit, None))
    if fn is not None:
        return fn(qty)
    if fallback_serving_g is not None:
        return qty * fallback_serving_g
    return None
