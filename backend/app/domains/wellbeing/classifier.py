"""Default domain → category classifier for wellbeing tracked domains.

Categories: ``social``, ``entertainment``, ``news``, ``professional``, ``other``.
Per-user override lives in ``wellbeing_tracked_domains.category``; this module
is the fallback when no override exists.
"""

from __future__ import annotations

DEFAULT_CATEGORY_MAP: dict[str, str] = {
    "x.com": "social",
    "twitter.com": "social",
    "reddit.com": "social",
    "instagram.com": "social",
    "tiktok.com": "entertainment",
    "threads.net": "social",
    "youtube.com": "entertainment",
    "netflix.com": "entertainment",
    "twitch.tv": "entertainment",
    "linkedin.com": "professional",
    "news.ycombinator.com": "news",
}

# Default seed list inserted on a user's first successful /exchange.
SEED_DOMAINS: list[str] = [
    "x.com",
    "twitter.com",
    "reddit.com",
    "youtube.com",
    "netflix.com",
    "instagram.com",
    "tiktok.com",
    "twitch.tv",
    "threads.net",
    "linkedin.com",
    "news.ycombinator.com",
]


def categorize(domain: str) -> str:
    """Return the default category for a domain, falling back to ``other``."""
    return DEFAULT_CATEGORY_MAP.get(domain.lower(), "other")
