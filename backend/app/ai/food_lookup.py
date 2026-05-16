"""Per-ingredient food lookup chain: local → USDA → LLM → unresolved."""

import logging
import re
import uuid
from dataclasses import dataclass

import httpx
from pydantic import BaseModel
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.llm import LiteLLMClient
from app.domains.foods.models import FoodItem

logger = logging.getLogger(__name__)

USDA_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
USDA_TIMEOUT = 4.0


def normalize(name: str) -> str:
    n = name.lower().strip()
    n = re.sub(r"[^a-z0-9 ]+", "", n)
    return re.sub(r"\s+", " ", n)


@dataclass
class LookupResult:
    food_item: FoodItem | None
    source: str  # local | usda | llm | unresolved
    confidence: str
    issue: str | None = None


class _LLMMacroEstimate(BaseModel):
    kcal: float
    protein_g: float = 0
    carbs_g: float = 0
    fat_g: float = 0
    fiber_g: float | None = None
    confidence: str = "medium"


class FoodLookup:
    def __init__(
        self,
        db: AsyncSession,
        user_id: str,
        llm: LiteLLMClient | None,
        usda_api_key: str,
    ):
        self.db = db
        self.user_id = user_id
        self.llm = llm
        self.usda_api_key = usda_api_key

    async def resolve(self, name: str) -> LookupResult:
        norm = normalize(name)
        # Tier 1 — local
        local = await self._local_lookup(norm)
        if local is not None:
            return LookupResult(food_item=local, source=local.source, confidence=local.confidence)

        # Tier 2 — USDA (only if key configured)
        if self.usda_api_key:
            try:
                usda_food = await self._usda_lookup(name)
                if usda_food is not None:
                    return LookupResult(food_item=usda_food, source="usda", confidence="high")
            except Exception as exc:
                logger.warning("USDA lookup failed for %s: %s", name, exc)

        # Tier 3 — LLM fallback
        if self.llm is not None:
            try:
                llm_food = await self._llm_lookup(name)
                if llm_food is not None:
                    return LookupResult(food_item=llm_food, source="llm", confidence="medium")
            except Exception as exc:
                logger.warning("LLM food lookup failed for %s: %s", name, exc)

        # Tier 4 — unresolved
        return LookupResult(
            food_item=None,
            source="unresolved",
            confidence="low",
            issue=f"{name}: lookup failed",
        )

    async def _local_lookup(self, norm: str) -> FoodItem | None:
        stmt = (
            select(FoodItem)
            .where(or_(FoodItem.name_normalized == norm, FoodItem.aliases.contains([norm])))
            .order_by(desc(FoodItem.created_by == self.user_id), FoodItem.confidence.desc())
            .limit(1)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def _usda_lookup(self, name: str) -> FoodItem | None:
        params = {
            "api_key": self.usda_api_key,
            "query": name,
            "dataType": "Foundation,SR Legacy",
            "pageSize": 1,
        }
        async with httpx.AsyncClient(timeout=USDA_TIMEOUT) as client:
            r = await client.get(USDA_URL, params=params)
        if r.status_code >= 500 or r.status_code == 429:
            await log_llm_call(
                self.db,
                self.user_id,
                "food_lookup_usda",
                name,
                {"status": r.status_code},
                "usda",
            )
            return None
        r.raise_for_status()
        data = r.json()
        foods = data.get("foods") or []
        if not foods:
            return None
        f = foods[0]
        nutrients = {
            str(n.get("nutrientNumber")): n.get("value") for n in f.get("foodNutrients", [])
        }
        food = FoodItem(
            id=str(uuid.uuid4()),
            name=f["description"].lower(),
            name_normalized=normalize(f["description"]),
            aliases=[],
            kcal_per_100g=nutrients.get("208") or 0,
            protein_g_per_100g=nutrients.get("203"),
            carbs_g_per_100g=nutrients.get("205"),
            fat_g_per_100g=nutrients.get("204"),
            fiber_g_per_100g=nutrients.get("291"),
            source="usda",
            source_ref=str(f.get("fdcId")),
            confidence="high",
            created_by=None,
        )
        self.db.add(food)
        await self.db.flush()
        await log_llm_call(
            self.db,
            self.user_id,
            "food_lookup_usda",
            name,
            {"fdcId": f.get("fdcId"), "kcal": food.kcal_per_100g},
            "usda",
        )
        return food

    async def _llm_lookup(self, name: str) -> FoodItem | None:
        prompt = (
            f'Estimate per-100g macros for "{name}" (Indian food context if culturally '
            "implied). Return JSON: {kcal, protein_g, carbs_g, fat_g, fiber_g, "
            "confidence, reasoning_brief}. confidence: 'medium' for common foods, "
            "'low' for unusual ones."
        )
        estimate = await self.llm.complete(prompt, response_model=_LLMMacroEstimate)
        food = FoodItem(
            id=str(uuid.uuid4()),
            name=name.lower(),
            name_normalized=normalize(name),
            aliases=[],
            kcal_per_100g=estimate.kcal,
            protein_g_per_100g=estimate.protein_g,
            carbs_g_per_100g=estimate.carbs_g,
            fat_g_per_100g=estimate.fat_g,
            fiber_g_per_100g=estimate.fiber_g,
            source="llm",
            source_ref=self.llm.model,
            confidence="medium",  # capped regardless of self-report
            created_by=None,
        )
        self.db.add(food)
        await self.db.flush()
        await log_llm_call(
            self.db,
            self.user_id,
            "food_lookup_llm",
            name,
            {"kcal": estimate.kcal},
            self.llm.model,
        )
        return food
