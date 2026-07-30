from typing import Literal

HealthDomain = Literal["physical", "mental"]
HealthSourceType = Literal["direct", "journal"]
BleedFlow = Literal["spotting", "light", "medium", "heavy"]

HEALTH_DOMAINS = ("physical", "mental")
BRIEF_SCOPES = ("physical", "mental", "combined")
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

# ponytail: synchronous keyword inference; add semantic classification if it proves too shallow.
_CATEGORY_KEYWORDS = {
    "physical": {
        "Pain": ("pain", "ache", "headache", "migraine", "cramp", "sore"),
        "Digestive": ("stomach", "nausea", "vomit", "bowel", "constipat", "diarrhea", "bloat"),
        "Breathing": ("breath", "cough", "wheeze", "asthma", "chest tight"),
        "Skin": ("skin", "rash", "itch", "acne", "eczema", "hive"),
        "Neurological": ("dizzy", "vertigo", "numb", "tingl", "seizure", "brain fog"),
        "Sleep and energy": ("sleep", "fatigue", "tired", "energy", "insomnia"),
        "Reproductive and period": ("period", "menstrual", "ovulat", "pelvic", "pregnan"),
    },
    "mental": {
        "Anxiety and stress": ("anx", "panic", "stress", "worry"),
        "Mood and emotions": ("mood", "sad", "depress", "angry", "irritable", "burnout"),
        "Sleep": ("sleep", "insomnia", "nightmare"),
        "Energy and motivation": ("energy", "motivat", "fatigue", "procrastinat"),
        "Attention and thought": ("focus", "attention", "concentrat", "thought", "brain fog"),
    },
}


def normalize_issue_name(value: str) -> str:
    normalized = " ".join(value.casefold().split())
    if not normalized:
        raise ValueError("Issue name is required")
    return normalized


def infer_health_category(domain: str, issue_name: str, existing_categories: list[str]) -> str:
    normalized = normalize_issue_name(issue_name)
    for category in [*existing_categories, *CATEGORIES_BY_DOMAIN[domain]]:
        if category.casefold() in normalized or normalized in category.casefold():
            return category
    for category, keywords in _CATEGORY_KEYWORDS[domain].items():
        if any(keyword in normalized for keyword in keywords):
            return category
    return " ".join(word.capitalize() for word in normalized.split())[:64]
