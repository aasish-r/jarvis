"""The ``coaching.methods`` Capability (#184).

The capability is the model-facing read of the method contract: the optional
strategies this user allows plus the core rules that always apply. These tests
run it against the real test database, so the settings seam is exercised too.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.ai.capabilities.coaching_methods import MethodsInput, methods_capability
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.domains.coaching.methods import CORE_RULES
from app.domains.settings.methods import COACH_METHOD_KEYS


def _ctx(db, user) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=date(2026, 10, 19))


def test_capability_is_a_read_named_for_the_coaching_namespace():
    assert methods_capability.name == "coaching.methods"
    assert methods_capability.namespace == "coaching"
    assert methods_capability.permission_scope is PermissionScope.read


@pytest.mark.asyncio
async def test_capability_returns_the_enabled_methods_and_the_fixed_rules(db, sample_user):
    result = await methods_capability.run(_ctx(db, sample_user), MethodsInput())

    assert [method["key"] for method in result.output["methods"]] == list(COACH_METHOD_KEYS)
    assert result.output["core_rules"] == list(CORE_RULES)
    assert set(result.output["methods"][0]) == {"key", "name", "when_it_applies"}


@pytest.mark.asyncio
async def test_capability_reflects_a_switched_off_method(db, sample_user):
    from app.domains.settings.service import get_or_create

    settings = await get_or_create(db, sample_user.id)
    settings.coach_methods = {**settings.coach_methods, "coping_plan": False}
    await db.flush()

    result = await methods_capability.run(_ctx(db, sample_user), MethodsInput())

    keys = {method["key"] for method in result.output["methods"]}
    assert "coping_plan" not in keys
    assert "anchor_if_then" in keys
    # Core rules are not a setting: they are still all there.
    assert result.output["core_rules"] == list(CORE_RULES)
