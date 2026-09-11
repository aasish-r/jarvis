"""Capabilities over the guidelines domain.

Thin wrappers over `app.domains.guidelines.service`; no domain logic lives here.
The list Capability surfaces the `guidelines.list` View Component from real rows,
and the write Capabilities declare an ``UndoSpec`` so the Assistant can offer undo.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ModelTier,
    PermissionScope,
    UndoSpec,
    ViewReference,
)
from app.domains.guidelines import service as guidelines_service


class ListGuidelinesInput(BaseModel):
    status: str | None = Field(
        default=None,
        description="Optional status filter: 'active' or 'archived'. Omit for all.",
    )


class GuidelineSummary(BaseModel):
    id: str
    text: str
    is_hard: bool
    dow_mask: str
    status: str


class ListGuidelinesOutput(BaseModel):
    guidelines: list[GuidelineSummary]


async def _run_list(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, ListGuidelinesInput)
    guidelines = await guidelines_service.list_guidelines(
        context.db, context.user_id, status=params.status
    )
    summaries = [
        GuidelineSummary(
            id=guideline.id,
            text=guideline.text,
            is_hard=guideline.is_hard,
            dow_mask=guideline.dow_mask,
            status=guideline.status,
        )
        for guideline in guidelines
    ]
    payload = ListGuidelinesOutput(guidelines=summaries).model_dump(mode="json")
    return CapabilityResult(
        output=payload,
        views=[
            ViewReference(
                component_id="guidelines.list",
                title="Guideline list",
                params={"guidelines": payload["guidelines"]},
            )
        ],
    )


list_guidelines_capability = Capability(
    name="guidelines.list",
    description=(
        "List the user's guidelines, optionally filtered by status. Use this "
        "whenever the user asks to see, find, or review their guidelines or rules."
    ),
    input_schema=ListGuidelinesInput,
    output_schema=ListGuidelinesOutput,
    permission_scope=PermissionScope.read,
    model_tier=ModelTier.fast,
    run=_run_list,
)


class CreateGuidelineInput(BaseModel):
    text: str = Field(
        min_length=3, description="The guideline in plain language, e.g. 'No caffeine after 2pm'."
    )
    is_hard: bool = Field(
        default=False,
        description="True makes it a hard rule the planner must not violate.",
    )
    dow_mask: str = Field(
        default="MTWTFSS",
        description=(
            "Seven characters in MTWTFSS order; use '-' for off days, e.g. "
            "'MTWTF--' for weekdays only."
        ),
    )


class CreateGuidelineOutput(BaseModel):
    guideline_id: str
    text: str
    status: str


async def _run_create(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, CreateGuidelineInput)
    guideline = await guidelines_service.create_guideline(
        context.db, context.user_id, params.model_dump(mode="json")
    )
    output = CreateGuidelineOutput(
        guideline_id=guideline.id, text=guideline.text, status=guideline.status
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="guidelines.archive", params={"guideline_id": guideline.id}),
    )


create_guideline_capability = Capability(
    name="guidelines.create",
    description=(
        "Create a new guideline or rule. Use this when the user asks to add a "
        "rule they want the planner to respect. The write applies immediately "
        "and can be undone."
    ),
    input_schema=CreateGuidelineInput,
    output_schema=CreateGuidelineOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_create,
)


class UpdateGuidelineInput(BaseModel):
    guideline_id: str = Field(description="Id of the guideline to update.")
    text: str | None = Field(default=None, min_length=3)
    is_hard: bool | None = None
    dow_mask: str | None = Field(
        default=None,
        description="Seven characters in MTWTFSS order; '-' for off days.",
    )
    status: Literal["active", "archived"] | None = None


class UpdateGuidelineOutput(BaseModel):
    guideline_id: str
    text: str
    status: str


async def _run_update(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, UpdateGuidelineInput)
    guideline = await guidelines_service.get_guideline(
        context.db, context.user_id, params.guideline_id
    )
    if guideline is None:
        raise ValueError(f"guideline '{params.guideline_id}' not found")
    data = params.model_dump(mode="json", exclude_unset=True, exclude_none=True)
    data.pop("guideline_id", None)
    if not data:
        raise ValueError("no fields to update")
    undo_params = {"guideline_id": guideline.id}
    for key in data:
        undo_params[key] = guideline.text if key == "text" else getattr(guideline, key)
    updated = await guidelines_service.update_guideline(context.db, guideline, data)
    output = UpdateGuidelineOutput(
        guideline_id=updated.id, text=updated.text, status=updated.status
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(capability="guidelines.update", params=undo_params),
    )


update_guideline_capability = Capability(
    name="guidelines.update",
    description=(
        "Update an existing guideline's text, strictness, days, or status. The "
        "write applies immediately and can be undone."
    ),
    input_schema=UpdateGuidelineInput,
    output_schema=UpdateGuidelineOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_update,
)


class ArchiveGuidelineInput(BaseModel):
    guideline_id: str = Field(description="Id of the guideline to archive.")


class ArchiveGuidelineOutput(BaseModel):
    guideline_id: str
    text: str
    status: str


async def _run_archive(context: CapabilityContext, params: BaseModel) -> CapabilityResult:
    assert isinstance(params, ArchiveGuidelineInput)
    guideline = await guidelines_service.get_guideline(
        context.db, context.user_id, params.guideline_id
    )
    if guideline is None:
        raise ValueError(f"guideline '{params.guideline_id}' not found")
    archived = await guidelines_service.archive_guideline(context.db, guideline)
    output = ArchiveGuidelineOutput(
        guideline_id=archived.id, text=archived.text, status=archived.status
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(
            capability="guidelines.update",
            params={"guideline_id": archived.id, "status": "active"},
        ),
    )


archive_guideline_capability = Capability(
    name="guidelines.archive",
    description=(
        "Archive a guideline so it no longer applies, without deleting its "
        "history. The write applies immediately and can be undone."
    ),
    input_schema=ArchiveGuidelineInput,
    output_schema=ArchiveGuidelineOutput,
    permission_scope=PermissionScope.write,
    model_tier=ModelTier.fast,
    run=_run_archive,
)
