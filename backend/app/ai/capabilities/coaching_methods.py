"""The ``coaching.methods`` Capability: the method set as a readable contract.

Ruling 22: the method is data, not prompt prose. The coach must be able to ask
which optional strategies this user allows and must never invent one that is
switched off. Core rules come back on every read because they cannot be
switched off — they are structure, not preference.

This is a read-only Capability. It writes nothing and renders no View Component:
the answer is the model's sentence, backed by the deterministic catalogue in
``app.domains.coaching.methods``.
"""

from __future__ import annotations

from pydantic import BaseModel

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    typed_runner,
)
from app.domains.coaching.methods import CORE_RULES, enabled_methods
from app.domains.settings.service import get_or_create as get_or_create_settings


class MethodsInput(BaseModel):
    """No inputs: the method set is the caller's own setting."""


class MethodSummary(BaseModel):
    key: str
    name: str
    when_it_applies: str


class MethodsOutput(BaseModel):
    methods: list[MethodSummary]
    core_rules: list[str]


@typed_runner(MethodsInput)
async def _run_methods(context: CapabilityContext, params: MethodsInput) -> CapabilityResult:
    settings = await get_or_create_settings(context.db, context.user_id)
    output = MethodsOutput(
        methods=[
            MethodSummary(
                key=method.key,
                name=method.name,
                when_it_applies=method.when_it_applies,
            )
            for method in enabled_methods(settings)
        ],
        core_rules=list(CORE_RULES),
    )
    return CapabilityResult(output=output.model_dump(mode="json"))


methods_capability = Capability(
    name="coaching.methods",
    description=(
        "Read which coaching strategies the user allows (anchoring with if–then, "
        "smallest step, obstacle contrast, coping plan, fresh start) and the core "
        "rules that always apply. Check this before proposing a plan so you never "
        "use a method the user switched off."
    ),
    input_schema=MethodsInput,
    output_schema=MethodsOutput,
    permission_scope=PermissionScope.read,
    run=_run_methods,
)
