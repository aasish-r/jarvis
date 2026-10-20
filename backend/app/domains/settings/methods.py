"""The optional coaching methods a user may switch on or off (#184).

The method *catalogue* — names, descriptions, examples and core rules — lives in
``app.domains.coaching.methods`` because it is coaching vocabulary. This module
owns only the storage contract: the key list, the all-on default and the
normalizer for the ``UserSettings.coach_methods`` JSON column.

It is pure and imports nothing from coaching on purpose. Settings is a lower
layer than coaching (the coach reads consent and settings), so the key list
cannot live in the coaching package without creating a settings → coaching import
cycle. Coaching imports these constants instead; the keys therefore have exactly
one definition.
"""

from __future__ import annotations

from collections.abc import Mapping

COACH_METHOD_KEYS: tuple[str, ...] = (
    "anchor_if_then",
    "smallest_step",
    "obstacle_contrast",
    "coping_plan",
    "fresh_start",
)

DEFAULT_COACH_METHODS: dict[str, bool] = {key: True for key in COACH_METHOD_KEYS}


def normalize_coach_methods(raw: Mapping[str, bool] | None) -> dict[str, bool]:
    """Merge a stored method map over the all-on default, keeping known keys only.

    Normalizing on read means a user who never touched the setting gets every
    method, a row written before a method existed still gets it, and an unknown
    stored key (from a removed method) is ignored rather than breaking the row.
    """
    normalized = dict(DEFAULT_COACH_METHODS)
    if raw:
        for key in COACH_METHOD_KEYS:
            if key in raw:
                normalized[key] = bool(raw[key])
    return normalized
