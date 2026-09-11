"""The `assistant.report_limitation` Capability.

The reliable way for the Assistant to surface an unmet intent: the model calls
this when none of its other tools can satisfy the request, and the Limitation is
recorded through the limitations domain service (ADR-0002, ADR-0003).
"""

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ModelTier,
    PermissionScope,
)
from app.domains.limitations import service as limitations_service


class ReportLimitationInput(BaseModel):
    intent: str = Field(
        description=(
            "A short, third-person summary of what the user asked for that no "
            "available tool can do, e.g. 'log a meal from the conversation'."
        ),
    )
    capability_key: str | None = Field(
        default=None,
        description=(
            "Optional normalized capability key when the request maps to an "
            "obvious missing capability, e.g. 'nutrition.log_meal'. Omit otherwise."
        ),
    )


class ReportLimitationOutput(BaseModel):
    recorded: bool


async def _run(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, ReportLimitationInput)
    limitation = await limitations_service.record_limitation(
        context.db, context.user_id, params.intent, params.capability_key
    )
    output = ReportLimitationOutput(recorded=True)
    return CapabilityResult(output={**output.model_dump(), "count": limitation.count})


report_limitation_capability = Capability(
    name="assistant.report_limitation",
    description=(
        "Record that the user asked for something none of your other tools can do, "
        "then tell them clearly you cannot help with that yet. Use this whenever the "
        "request is unmet; never invent data or a tool to cover for it."
    ),
    input_schema=ReportLimitationInput,
    output_schema=ReportLimitationOutput,
    permission_scope=PermissionScope.read,
    model_tier=ModelTier.fast,
    run=_run,
    always_available=True,
)
