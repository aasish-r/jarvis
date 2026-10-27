"""Capabilities over the learnings domain.

Thin wrappers over `app.domains.learnings.service`; no domain logic lives here.
A Learning is a durable lesson the user wants to keep and revisit, with dated
evidence — it is not a Note, which is reference material in a list. The create
Capability is in the always-on core: before it existed, a production request to
"save it as a learning" had no learning tool to call, so the model filed a note
in a list named "Learning" (2026-10-27 incident).

The write Capabilities declare an ``UndoSpec`` so the Assistant can offer undo.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    PermissionScope,
    UndoSpec,
    typed_runner,
)
from app.domains.learnings import service as learnings_service
from app.domains.learnings.schemas import LearningCreate


def _required_text(value: str, label: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError(f"{label} must not be blank")
    return text


class ListLearningsInput(BaseModel):
    status: Literal["active", "all"] = Field(
        default="active",
        description="'active' (default) or 'all' to include archived learnings.",
    )


class LearningSummary(BaseModel):
    id: str
    title: str
    lesson: str
    tags: list[str] = Field(default_factory=list)
    status: str
    evidence_counts: dict[str, int]


class ListLearningsOutput(BaseModel):
    total: int
    learnings: list[LearningSummary]


@typed_runner(ListLearningsInput)
async def _run_list(context: CapabilityContext, params: ListLearningsInput) -> CapabilityResult:
    status = "active" if params.status == "active" else None
    rows = await learnings_service.list_learnings(context.db, context.user_id, status=status)
    summaries = [
        LearningSummary(
            id=learning.id,
            title=learning.title,
            lesson=learning.lesson,
            tags=list(learning.tags or []),
            status=learning.status,
            evidence_counts=counts,
        )
        for learning, counts in rows
    ]
    output = ListLearningsOutput(total=len(summaries), learnings=summaries)
    return CapabilityResult(output=output.model_dump(mode="json"))


list_learnings_capability = Capability(
    name="learnings.list",
    description=(
        "List every learning the user keeps (a durable lesson, with tags and "
        "evidence counts), newest first. Use before saving a lesson that may "
        "already exist."
    ),
    input_schema=ListLearningsInput,
    output_schema=ListLearningsOutput,
    permission_scope=PermissionScope.read,
    run=_run_list,
)


class CreateLearningInput(BaseModel):
    title: str = Field(description="A short name for the lesson, in the user's words.")
    lesson: str = Field(description="The lesson itself: what the user learned, stated plainly.")
    tags: list[str] = Field(
        default_factory=list,
        description="Free-form tags, e.g. 'distribution'; reuse existing tags when they fit.",
    )

    @field_validator("title")
    @classmethod
    def _title_required(cls, value: str) -> str:
        return _required_text(value, "title")

    @field_validator("lesson")
    @classmethod
    def _lesson_required(cls, value: str) -> str:
        return _required_text(value, "lesson")


class CreateLearningOutput(BaseModel):
    learning_id: str
    title: str
    lesson: str
    tags: list[str] = Field(default_factory=list)


@typed_runner(CreateLearningInput)
async def _run_create(context: CapabilityContext, params: CreateLearningInput) -> CapabilityResult:
    # The domain's create contract owns validation and tag normalization, so the
    # Assistant and the web page store the same Learning for the same input.
    payload = LearningCreate.model_validate(params.model_dump())
    learning = await learnings_service.create_learning(
        context.db, context.user_id, payload.model_dump()
    )
    output = CreateLearningOutput(
        learning_id=learning.id,
        title=learning.title,
        lesson=learning.lesson,
        tags=list(learning.tags or []),
    )
    return CapabilityResult(
        output=output.model_dump(),
        undo=UndoSpec(
            capability="learnings.archive",
            params={"learning_id": learning.id},
        ),
    )


create_learning_capability = Capability(
    name="learnings.create",
    description=(
        "Save a learning: a durable lesson or principle the user wants to keep and "
        "revisit, with tags. Use for 'save it as a learning' or when the user states "
        "a lesson about themselves; notes are reference material, not lessons. "
        "Applies immediately; undoable."
    ),
    input_schema=CreateLearningInput,
    output_schema=CreateLearningOutput,
    permission_scope=PermissionScope.write,
    core=True,
    run=_run_create,
)


class ArchiveLearningInput(BaseModel):
    learning_id: str = Field(
        description="Id of the learning; resolve it with learnings__list first."
    )


class ArchiveLearningOutput(BaseModel):
    learning_id: str
    title: str
    status: str


@typed_runner(ArchiveLearningInput)
async def _run_archive(
    context: CapabilityContext, params: ArchiveLearningInput
) -> CapabilityResult:
    learning = await learnings_service.get_learning(context.db, context.user_id, params.learning_id)
    if learning is None:
        raise ValueError(f"learning '{params.learning_id}' not found")
    learning = await learnings_service.archive_learning(context.db, learning)
    output = ArchiveLearningOutput(
        learning_id=learning.id, title=learning.title, status=learning.status
    )
    return CapabilityResult(output=output.model_dump())


archive_learning_capability = Capability(
    name="learnings.archive",
    description=(
        "Archive a learning so it no longer appears in the active list, keeping it "
        "out of the way. Applies immediately; not undoable."
    ),
    input_schema=ArchiveLearningInput,
    output_schema=ArchiveLearningOutput,
    permission_scope=PermissionScope.write,
    run=_run_archive,
)
