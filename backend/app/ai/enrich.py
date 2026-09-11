"""Post-extraction enrichment: resolve meal ingredients via FoodLookup."""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.food_lookup import FoodLookup
from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractedItem
from app.ai.unit_conversion import UNIT_TO_GRAMS, to_grams_async

logger = logging.getLogger(__name__)

# Piece-shaped units where the per-unit weight varies wildly between foods
# (a "piece" of uttapam is not the same as a "piece" of egg). When resolution
# falls through to a food's serving_weight_g, only curated rows (seed/usda/user)
# are trustworthy — an LLM-fabricated row's serving_weight_g is a guess that can
# silently produce wrong calories. See feedback_llm_food_no_default_serving and
# the millet-uttapam case (2026-05-28).
_AMBIGUOUS_PIECE_UNITS = frozenset({"piece", "pieces", "slice", "slices"})

# Sources whose serving_weight_g we trust as ground truth for piece resolution.
_TRUSTED_PIECE_SOURCES = frozenset({"seed", "usda", "user"})


def is_low_quality_meal_extraction(parsed: dict | None) -> bool:
    """Decide if an extracted meal is too thin to auto-commit.

    A meal is "low quality" when any of the following holds:
      - meal_type is missing/empty (NOT NULL column in nutrition_logs)
      - ingredients list is empty (no way to compute macros)
      - ingredients are present but enrichment yielded total_kcal=None or 0
        (everything was unresolved — would store a row with NULL macros)
      - ANY individual ingredient failed to compute kcal (kcal=0 with computed
        source, or unresolved ingredient). A partial failure produces a
        wrong-but-plausible total — fail loud and route to the bell for review.

    Such extractions must be staged as a pending suggestion in the bell so the
    user can correct them, rather than written straight to nutrition_logs and
    producing the "0 kcal mango" data-corruption seen in prod (2026-05-17) or
    the "10 sprays oil = 1237 kcal" miscomputation (2026-05-20).
    """
    pd = parsed or {}
    meal_type = (pd.get("meal_type") or "").strip()
    if not meal_type:
        return True
    ingredients = pd.get("ingredients") or []
    if not ingredients:
        return True
    # If enrichment has already run, total_kcal will be a number (or None when
    # nothing resolved). Pre-enrichment, total_kcal is absent — don't gate on
    # absence; only gate on a present-but-zero/None signal.
    if "total_kcal" in pd:
        kcal = pd.get("total_kcal")
        if not kcal:  # 0, 0.0, or None
            return True
        # Per-ingredient failure check: if enrichment ran (each ingredient has
        # 'kcal' and 'source'), any ingredient that came back unresolved or
        # with kcal=0 from a computed source means we're missing a real piece
        # of the meal. Don't auto-commit a partial total.
        for ing in ingredients:
            if not isinstance(ing, dict):
                continue
            if "kcal" not in ing:
                continue  # not yet enriched
            if ing.get("source") == "unresolved":
                return True
            if ing.get("kcal_source") == "computed" and not ing.get("kcal"):
                return True
    return False


async def enrich_meal_extractions(
    db: AsyncSession,
    user_id: str,
    items: list[ExtractedItem],
    llm: LiteLLMClient | None,
    usda_api_key: str,
) -> list[ExtractedItem]:
    lookup = FoodLookup(db=db, user_id=user_id, llm=llm, usda_api_key=usda_api_key)
    for item in items:
        if item.type != "meal":
            continue
        pd = dict(item.parsed_data or {})
        ingredients = pd.get("ingredients") or []
        enriched: list[dict] = []
        issues: list[str] = []
        for ing in ingredients:
            result = await lookup.resolve(ing["name"])
            food = result.food_item
            user_kcal = ing.get("kcal_user_declared")

            if user_kcal is not None:
                kcal = float(user_kcal)
                if food and food.kcal_per_100g and food.kcal_per_100g > 0:
                    ratio = kcal / food.kcal_per_100g
                    protein = (food.protein_g_per_100g or 0) * ratio
                    carbs = (food.carbs_g_per_100g or 0) * ratio
                    fat = (food.fat_g_per_100g or 0) * ratio
                    fiber = food.fiber_g_per_100g
                    fiber_value = fiber * ratio if fiber else None
                    grams = round(ratio * 100, 1)
                else:
                    protein = 0
                    carbs = 0
                    fat = 0
                    fiber_value = None
                    grams = 0
                kcal_source = "user_declared"
                if result.issue:
                    issues.append(result.issue)
                issues.append(f"{ing['name']}: using user-declared {kcal:.0f} kcal")
            else:
                # Ambiguous-piece guard: when the user logs "1 piece <food>" but
                # the LLM didn't supply grams_per_unit AND the hardcoded
                # (unit, food_hint) dict has no entry AND the only grams source
                # would be an LLM-fabricated FoodItem.serving_weight_g, that
                # value is an unverified guess. Suppress the fallback and route
                # the meal to the bell instead of silently logging wrong kcal
                # (e.g. "millet uttapam = 100g = 180 kcal" when LLM guessed 100g).
                unit_lower = (ing["unit"] or "").lower()
                hint = ing.get("food_hint")
                hardcoded_hit = (unit_lower, hint) in UNIT_TO_GRAMS or (
                    unit_lower,
                    None,
                ) in UNIT_TO_GRAMS
                ambiguous_piece_unverified = (
                    unit_lower in _AMBIGUOUS_PIECE_UNITS
                    and not hardcoded_hit
                    and ing.get("grams_per_unit") is None
                    and food is not None
                    and food.source not in _TRUSTED_PIECE_SOURCES
                )

                fallback_serving = food.serving_weight_g if food else None
                if ambiguous_piece_unverified:
                    fallback_serving = None  # force fail-loud

                grams, unit_from_user = await to_grams_async(
                    qty=ing["qty"],
                    unit=ing["unit"],
                    food_name=ing["name"],
                    db=db,
                    user_id=user_id,
                    food_hint=hint,
                    fallback_serving_g=fallback_serving,
                    llm_grams_per_unit=ing.get("grams_per_unit"),
                )
                if grams is None:
                    grams = 0
                    if ambiguous_piece_unverified:
                        issues.append(
                            f"{ing['name']}: '{ing['qty']} {ing['unit']}' has no curated "
                            f"per-piece weight and no grams_per_unit was supplied — "
                            f"routing to suggestion bell for review."
                        )
                        # Override source so downstream gating + UI clearly
                        # signal "we don't know" rather than "computed from llm".
                        result.source = "unresolved"
                        result.confidence = "low"
                    else:
                        issues.append(f"{ing['name']}: unit '{ing['unit']}' unresolvable")
                factor = grams / 100 if grams else 0
                kcal = (food.kcal_per_100g if food else 0) * factor
                protein = (
                    (food.protein_g_per_100g if food else 0) * factor
                    if food and food.protein_g_per_100g
                    else 0
                )
                carbs = (
                    (food.carbs_g_per_100g if food else 0) * factor
                    if food and food.carbs_g_per_100g
                    else 0
                )
                fat = (
                    (food.fat_g_per_100g if food else 0) * factor
                    if food and food.fat_g_per_100g
                    else 0
                )
                fiber = food.fiber_g_per_100g if food else None
                fiber_value = fiber * factor if fiber else None
                kcal_source = "computed"
                if result.issue:
                    issues.append(result.issue)
                # Upgrade confidence when unit conversion came from user's saved data
                if unit_from_user and result.confidence != "high":
                    result.confidence = "high"

            enriched.append(
                {
                    **ing,
                    "grams_equivalent": grams,
                    "kcal": round(kcal, 1),
                    "protein_g": round(protein, 1),
                    "carbs_g": round(carbs, 1),
                    "fat_g": round(fat, 1),
                    "fiber_g": round(fiber_value, 1) if fiber_value is not None else None,
                    "confidence": result.confidence,
                    "source": result.source,
                    "food_item_id": food.id if food else None,
                    "kcal_source": kcal_source,
                }
            )
        # Meal-level user-declared kcal ("290 cal of salad with X, Y, Z"): scale
        # each ingredient's kcal/macros so the sum matches the user's stated meal
        # total, instead of trusting the LLM's components. Prevents the prod bug
        # (2026-05-20) where the LLM emitted both a phantom parent ingredient AND
        # the children, double-counting to 714 kcal for a "290 cal" meal.
        meal_kcal_declared = pd.get("meal_kcal_user_declared")
        any_ingredient_user_kcal = any(
            (i or {}).get("kcal_user_declared") is not None for i in ingredients
        )
        if (
            meal_kcal_declared is not None
            and meal_kcal_declared > 0
            and enriched
            and not any_ingredient_user_kcal
        ):
            computed_total = sum(e.get("kcal") or 0 for e in enriched)
            if computed_total > 0:
                ratio = float(meal_kcal_declared) / computed_total
                for e in enriched:
                    e["kcal"] = round((e.get("kcal") or 0) * ratio, 1)
                    e["protein_g"] = round((e.get("protein_g") or 0) * ratio, 1)
                    e["carbs_g"] = round((e.get("carbs_g") or 0) * ratio, 1)
                    e["fat_g"] = round((e.get("fat_g") or 0) * ratio, 1)
                    if e.get("fiber_g") is not None:
                        e["fiber_g"] = round(e["fiber_g"] * ratio, 1)
                    e["kcal_source"] = "meal_user_declared"
                issues.append(
                    f"meal: scaled ingredient macros to user-declared "
                    f"{float(meal_kcal_declared):.0f} kcal (computed {computed_total:.0f})"
                )
            else:
                # Components unresolved — distribute the meal kcal evenly across them
                # so the total still reflects the user's stated value. Macros stay 0.
                per_ing = float(meal_kcal_declared) / len(enriched)
                for e in enriched:
                    e["kcal"] = round(per_ing, 1)
                    e["kcal_source"] = "meal_user_declared"
                issues.append(
                    f"meal: components unresolved; spread user-declared "
                    f"{float(meal_kcal_declared):.0f} kcal evenly across ingredients"
                )

        # Phase 4 portion math: compute prepared_total_g from resolved ingredient
        # grams, then scale each ingredient's kcal/macros by consumed_g / prepared_total_g
        # so downstream sums (countable totals + persisted ingredient rows) reflect
        # what the user actually ATE rather than the full prepared composition.
        prepared_total_g = sum(e.get("grams_equivalent") or 0 for e in enriched)
        consumed_g = pd.get("consumed_g")
        consumed_fraction = pd.get("consumed_fraction")

        # Ingredients expected to be computed from grams but that came back with
        # 0g (unit conversion failed). Their mass is missing from
        # prepared_total_g, so scaling by consumed_g / prepared_total_g would
        # redistribute that missing mass onto the ingredients that DID resolve.
        # Prod 2026-09-11: "800g millet curd rice" — millets resolved to 0g, so
        # prepared_total_g was 200g and curd was 4x-inflated to 240 kcal.
        unresolved_grams = [
            e
            for e in enriched
            if e.get("kcal_source") == "computed" and not e.get("grams_equivalent")
        ]

        # Resolve fractional cue ("had half of the salad") into an absolute consumed_g
        # using the ingredient-sum prepared total. Numeric consumed_g (when explicit)
        # always wins over the fraction.
        if consumed_g is None and consumed_fraction is not None and prepared_total_g > 0:
            consumed_g = round(prepared_total_g * float(consumed_fraction), 1)

        if consumed_g is not None:
            if prepared_total_g > 0 and not unresolved_grams:
                ratio = consumed_g / prepared_total_g
                for e in enriched:
                    e["kcal"] = round((e.get("kcal") or 0) * ratio, 1)
                    e["protein_g"] = round((e.get("protein_g") or 0) * ratio, 1)
                    e["carbs_g"] = round((e.get("carbs_g") or 0) * ratio, 1)
                    e["fat_g"] = round((e.get("fat_g") or 0) * ratio, 1)
                    if e.get("fiber_g") is not None:
                        e["fiber_g"] = round(e["fiber_g"] * ratio, 1)
                # grams_equivalent stays as the PREPARED grams per CONTEXT D-04 +
                # SPEC §constraint: ingredient.grams_equivalent is recipe view; only
                # kcal/macros reflect the consumed amount.
            elif prepared_total_g > 0:
                # Fail-loud: some ingredient mass is unaccounted for, so the
                # prepared total is understated. Do NOT scale — scaling would
                # attribute the missing mass to the resolved ingredients.
                names = ", ".join(e["name"] for e in unresolved_grams)
                issues.append(
                    f"consumed_g={consumed_g} declared but ingredients without "
                    f"resolvable grams ({names}) understate prepared_total_g="
                    f"{round(prepared_total_g, 1)}. Cannot scale; total_kcal nulled."
                )
            else:
                # Fail-loud: consumed_g declared but prepared_total_g resolves to 0
                # (every ingredient unresolved or zero-grams). Surface the issue and
                # null the total — do NOT divide by zero or substitute a default.
                issues.append(
                    f"consumed_g={consumed_g} declared but prepared_total_g resolved to "
                    "0 (no ingredient grams). Cannot scale; total_kcal nulled."
                )

        pd["prepared_total_g"] = prepared_total_g if prepared_total_g > 0 else None
        pd["consumed_g"] = consumed_g

        countable = [e for e in enriched if not (e["source"] == "unresolved" and e["kcal"] == 0)]
        pd["ingredients"] = enriched
        # When user declared a meal-level kcal AND no portion-consumption modifier
        # was applied, that value is authoritative — don't let proportional-scaling
        # rounding drift change the headline number. If consumed_g/consumed_fraction
        # was set, fall through to the per-ingredient sum (which is already scaled).
        if (
            meal_kcal_declared is not None
            and meal_kcal_declared > 0
            and enriched
            and not any_ingredient_user_kcal
            and consumed_g is None
        ):
            pd["total_kcal"] = round(float(meal_kcal_declared), 1)
        else:
            pd["total_kcal"] = round(sum(e["kcal"] for e in countable), 1) if countable else None
        pd["total_protein_g"] = (
            round(sum(e["protein_g"] for e in countable), 1) if countable else None
        )
        pd["total_carbs_g"] = round(sum(e["carbs_g"] for e in countable), 1) if countable else None
        pd["total_fat_g"] = round(sum(e["fat_g"] for e in countable), 1) if countable else None
        fiber_vals = [e["fiber_g"] for e in countable if e["fiber_g"] is not None]
        pd["total_fiber_g"] = round(sum(fiber_vals), 1) if fiber_vals else None

        # Fail-loud: when consumed_g was declared but the prepared total is
        # unusable (resolved to 0, or understated because some ingredients had no
        # resolvable grams), explicitly null all totals (the existing
        # countable/sum logic might still produce a wrong-but-plausible number).
        # The resolution_issue trail is already appended.
        if consumed_g is not None and (
            unresolved_grams or pd.get("prepared_total_g") is None or pd["prepared_total_g"] <= 0
        ):
            pd["total_kcal"] = None
            pd["total_protein_g"] = None
            pd["total_carbs_g"] = None
            pd["total_fat_g"] = None
            pd["total_fiber_g"] = None

        pd["resolution_issues"] = issues
        item.parsed_data = pd
    return items
