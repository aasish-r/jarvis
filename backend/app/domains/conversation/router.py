import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.assistant import AssistantEvent, get_assistant_llm, stream_turn
from app.ai.capabilities import get_capability_registry
from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.conversation.schemas import ConversationOut, MessageOut, TurnRequest
from app.domains.conversation.service import (
    clear_conversation,
    get_or_create_active,
    list_messages,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/conversation", tags=["conversation"])


async def _conversation_out(db: AsyncSession, user_id: str) -> ConversationOut:
    conversation = await get_or_create_active(db, user_id)
    messages = await list_messages(db, conversation.id)
    return ConversationOut(
        id=conversation.id,
        status=conversation.status,
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.get("", response_model=ConversationOut)
async def get_conversation_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _conversation_out(db, current_user.id)


@router.post("/clear", response_model=ConversationOut)
async def clear_conversation_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await clear_conversation(db, current_user.id)
    return await _conversation_out(db, current_user.id)


def _format_sse(event: AssistantEvent) -> str:
    payload: dict = {"type": event.type}
    if event.type == "token":
        payload["text"] = event.text
    elif event.type == "view" and event.view is not None:
        payload["view"] = event.view.to_dict()
    elif event.type == "done" and event.message is not None:
        payload["message_id"] = event.message.id
    elif event.type == "error":
        payload["message"] = event.text
    return f"event: {event.type}\ndata: {json.dumps(payload)}\n\n"


@router.post("/turn")
async def turn_route(
    req: TurnRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    llm=Depends(get_assistant_llm),
    registry=Depends(get_capability_registry),
):
    async def event_stream() -> AsyncIterator[str]:
        async for event in stream_turn(db, current_user.id, req.message, llm, registry):
            yield _format_sse(event)
        # The request boundary owns the transaction; the stream has finished, so
        # persist the turn before the response closes.
        await db.commit()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
