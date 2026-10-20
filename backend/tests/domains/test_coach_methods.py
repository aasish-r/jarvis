"""CoachMethod (#184): strategies are data, core rules are structure.

Ruling 22: anchoring and the other optional strategies are user-editable; the
four core rules never are. These tests pin the catalogue, the enabled/disabled
projection, the deterministic prose and the settings-backed capability output.
"""

from __future__ import annotations

from app.domains.coaching.methods import (
    COACH_METHODS,
    CORE_RULES,
    describe_enabled_methods,
    enabled_methods,
    method_is_enabled,
)
from app.domains.settings.methods import COACH_METHOD_KEYS, DEFAULT_COACH_METHODS
from app.domains.settings.schemas import CoachMethods, CoachMethodsUpdate


def test_the_catalogue_has_the_five_named_methods():
    assert tuple(method.key for method in COACH_METHODS) == COACH_METHOD_KEYS
    assert set(COACH_METHOD_KEYS) == {
        "anchor_if_then",
        "smallest_step",
        "obstacle_contrast",
        "coping_plan",
        "fresh_start",
    }
    for method in COACH_METHODS:
        assert method.name
        assert method.what_it_does
        assert method.when_it_applies
        assert method.example


def test_all_methods_default_on():
    assert {key: True for key in COACH_METHOD_KEYS} == DEFAULT_COACH_METHODS
    assert {method.key for method in enabled_methods(None)} == set(COACH_METHOD_KEYS)
    assert {method.key for method in enabled_methods({})} == set(COACH_METHOD_KEYS)


def test_switching_one_off_removes_it_from_the_enabled_set_and_the_prose():
    allowed = {**DEFAULT_COACH_METHODS, "fresh_start": False}

    enabled = enabled_methods(allowed)

    assert "fresh_start" not in {method.key for method in enabled}
    assert method_is_enabled(allowed, "fresh_start") is False
    assert method_is_enabled(allowed, "anchor_if_then") is True
    prose = describe_enabled_methods(allowed)
    assert "Anchor with if–then" in prose
    assert "Fresh start" not in prose


def test_unknown_method_keys_are_never_enabled():
    assert method_is_enabled({}, "hypnosis") is False


def test_core_rules_are_always_stated_and_cannot_be_switched_off():
    everything_off = {key: False for key in COACH_METHOD_KEYS}

    prose = describe_enabled_methods(everything_off)

    assert enabled_methods(everything_off) == ()
    assert "No optional method is enabled" in prose
    for rule in CORE_RULES:
        assert rule in prose
    # The four non-negotiables survive with nothing enabled.
    assert "Ask, don't prescribe" in prose
    assert "reason" in prose
    assert "sample size" in prose
    assert "No shame mechanics" in prose


def test_core_rules_are_not_part_of_the_stored_method_settings():
    assert set(CoachMethods.model_fields) == set(COACH_METHOD_KEYS)
    assert set(CoachMethodsUpdate.model_fields) == set(COACH_METHOD_KEYS)
    assert "core_rules" not in CoachMethods.model_fields
    assert len(CORE_RULES) == 4
