from typing import Literal

HealthDomain = Literal["physical", "mental"]
HealthSourceType = Literal["direct", "journal"]
BleedFlow = Literal["spotting", "light", "medium", "heavy"]

HEALTH_DOMAINS = ("physical", "mental")
HEALTH_SOURCE_TYPES = ("direct", "journal")
BLEED_FLOWS = ("spotting", "light", "medium", "heavy")
PHYSICAL_CATEGORIES = (
    "Pain",
    "Digestive",
    "Breathing",
    "Skin",
    "Neurological",
    "Sleep and energy",
    "Reproductive and period",
    "Other",
)
MENTAL_CATEGORIES = (
    "Anxiety and stress",
    "Mood and emotions",
    "Sleep",
    "Energy and motivation",
    "Attention and thought",
    "Other",
)
CATEGORIES_BY_DOMAIN = {"physical": PHYSICAL_CATEGORIES, "mental": MENTAL_CATEGORIES}


def normalize_issue_name(value: str) -> str:
    normalized = " ".join(value.casefold().split())
    if not normalized:
        raise ValueError("Issue name is required")
    return normalized
