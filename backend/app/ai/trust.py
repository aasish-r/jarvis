"""Permission-scope enforcement for Capabilities.

This is the trust spine (ticket #25). A Capability's declared scope decides how
its invocation routes:

- ``read`` runs freely.
- ``write`` auto-applies and, when it declares an ``UndoSpec``, is recorded so
  the user can undo it from the Conversation.
- ``destructive`` is always staged as a persisted ``PendingAction`` and only
  runs on the user's explicit approval. There is no global permission switch:
  the confirmation card is the guardrail, and an approved action records an
  undo when it declares one.

Every write/destructive execution is recorded in the AI audit log. The atomic
pending-action consume pattern is inherited from the Telegram flow.
"""

import enum
import json
import logging
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audit import log_llm_call
from app.ai.capabilities.contract import (
    Capability,
    CapabilityContext,
    CapabilityResult,
    ConfirmationItem,
    PermissionScope,
)
from app.ai.llm import get_llm_client
from app.ai.serialization import jsonable
from app.core.time import today
from app.domains.assistant_actions import service as actions_service
from app.domains.assistant_actions.models import AssistantAction, PendingAction

logger = logging.getLogger(__name__)


class TrustOutcome(enum.StrEnum):
    executed = "executed"
    staged = "staged"
    noop = "noop"
    """A staged action's predicate matched nothing, so nothing was staged."""


@dataclass
class TrustResult:
    outcome: TrustOutcome
    result: CapabilityResult | None = None
    pending: PendingAction | None = None
    action: AssistantAction | None = None
    message: str = ""


def summarize(capability: Capability, params) -> str:
    """A short, user-facing one-liner describing a Capability invocation."""
    if capability.summarize is not None:
        summary = capability.summarize(params).strip().rstrip(".")
        if summary:
            return summary
    if capability.label:
        return capability.label
    description = capability.description.strip().rstrip(".")
    first_sentence = description.split(".")[0].strip()
    return first_sentence or capability.name.replace(".", " ").capitalize()


async def _audit(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str | None,
    capability: Capability,
    params: dict,
    output: dict,
) -> None:
    await log_llm_call(
        db,
        user_id,
        action_type=f"assistant_capability:{capability.name}",
        input_summary=f"assistant called {capability.name} with {json.dumps(jsonable(params))}",
        output_data={
            "capability": capability.name,
            "permission_scope": capability.permission_scope.value,
            "conversation_id": conversation_id,
            "params": jsonable(params),
            "result": jsonable(output),
        },
        model_used="assistant_capability",
    )


async def run_capability(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str | None,
    capability: Capability,
    params,
    message_id: str | None = None,
) -> CapabilityResult:
    """Run a Capability, bypassing the trust gate, and audit if it mutates.

    Used for approved destructive actions and undos, where the user's explicit
    click *is* the confirmation.
    """
    context = CapabilityContext(
        db=db,
        user_id=user_id,
        today=await today(db, user_id),
        message_id=message_id,
        llm_factory=get_llm_client,
    )
    result = await capability.run(context, params)
    if capability.output_schema is not None:
        validated = capability.output_schema.model_validate(result.output)
        result.output = validated.model_dump(mode="json")
    if capability.permission_scope is not PermissionScope.read:
        await _audit(
            db,
            user_id=user_id,
            conversation_id=conversation_id,
            capability=capability,
            params=params.model_dump(mode="json"),
            output=result.output,
        )
    return result


async def execute(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str | None,
    capability: Capability,
    params,
    message_id: str | None = None,
) -> TrustResult:
    """Route one Capability invocation through its permission scope."""
    if capability.permission_scope is PermissionScope.destructive:
        summary: str
        items: list[ConfirmationItem] = []
        if capability.preview is not None:
            context = CapabilityContext(
                db=db,
                user_id=user_id,
                today=await today(db, user_id),
                message_id=message_id,
                llm_factory=get_llm_client,
            )
            preview = await capability.preview(context, params)
            if not preview.stage:
                # The predicate matched nothing: report it rather than staging a
                # no-op confirmation the user would have to dismiss.
                logger.info("Destructive capability no-op user=%s cap=%s", user_id, capability.name)
                return TrustResult(TrustOutcome.noop, message=preview.summary)
            summary = preview.summary.strip().rstrip(".") or summarize(capability, params)
            items = preview.items
        else:
            summary = summarize(capability, params)
        pending = await actions_service.create_pending(
            db,
            user_id=user_id,
            conversation_id=conversation_id,
            capability_name=capability.name,
            params=params.model_dump(mode="json"),
            summary=summary,
            items=[item.to_dict() for item in items],
        )
        return TrustResult(TrustOutcome.staged, pending=pending, message=summary)

    result = await run_capability(
        db,
        user_id=user_id,
        conversation_id=conversation_id,
        capability=capability,
        params=params,
        message_id=message_id,
    )
    action = None
    if capability.permission_scope is PermissionScope.write and result.undo is not None:
        action = await actions_service.record_action(
            db,
            user_id=user_id,
            conversation_id=conversation_id,
            capability_name=capability.name,
            params=params.model_dump(mode="json"),
            undo_capability_name=result.undo.capability,
            undo_params=result.undo.params,
        )
    return TrustResult(TrustOutcome.executed, result=result, action=action)
