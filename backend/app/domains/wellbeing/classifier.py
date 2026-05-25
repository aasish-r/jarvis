"""Default domain/package → category classifier for wellbeing tracking.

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

# ---------------------------------------------------------------------------
# Android package → category map (top attention-relevant apps)
# ---------------------------------------------------------------------------

ANDROID_PACKAGE_CATEGORIES: dict[str, str] = {
    "com.instagram.android": "social",
    "com.twitter.android": "social",
    "com.reddit.frontpage": "social",
    "com.zhiliaoapp.musically": "social",  # TikTok
    "com.facebook.katana": "social",
    "org.telegram.messenger": "social",
    "com.snapchat.android": "social",
    "com.whatsapp": "social",
    "com.google.android.youtube": "entertainment",
    "com.netflix.mediaclient": "entertainment",
    "com.spotify.music": "entertainment",
    "com.google.android.apps.magazines": "news",  # Google News
    "flipboard.app": "news",
    "com.linkedin.android": "professional",
    "com.slack": "professional",
}

# Default seed list inserted on first Android-device pairing.
ANDROID_SEED_PACKAGES: list[str] = [
    "com.instagram.android",
    "com.twitter.android",
    "com.reddit.frontpage",
    "com.zhiliaoapp.musically",
    "com.facebook.katana",
    "com.snapchat.android",
    "com.whatsapp",
    "com.google.android.youtube",
    "com.netflix.mediaclient",
    "com.spotify.music",
    "com.google.android.apps.magazines",
    "com.linkedin.android",
    "com.slack",
]


def classify(*, domain: str | None = None, app_package: str | None = None) -> str:
    """Classify a web domain or Android package into a category.

    Keyword-only. Supply exactly one of *domain* or *app_package*.
    Returns the category string (``social``, ``entertainment``, ``news``,
    ``professional``, or ``other``).
    """
    if domain is not None:
        return DEFAULT_CATEGORY_MAP.get(domain.lower(), "other")
    if app_package is not None:
        return ANDROID_PACKAGE_CATEGORIES.get(app_package.lower(), "other")
    return "other"


def categorize(domain: str) -> str:
    """Return the default category for a domain, falling back to ``other``.

    Backward-compatible wrapper around :func:`classify`.
    """
    return classify(domain=domain)
