"""One seam for recording an act the owner made in the app into their Conversation.

A domain outside ``conversation`` that changes something the owner may have
discussed with Jarvis (a focus session finished from the chip, #579) records it
here instead of importing ``conversation``. A direct import would add an edge to
the domain import graph and merge two documented cycle groups into one
(``tests/test_domain_import_graph.py``). This module sits outside
``app.domains`` and depends only on ``conversation.service``, which imports
nothing from other domains, so nothing can import it back.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.conversation.service import append_owner_act, get_active


async def record_owner_act(db: AsyncSession, user_id: str, act: str) -> None:
    """Append ``act`` as a hidden owner_act row to the owner's active Conversation.

    ``act`` is first person ("I finished the focus session at 03:42."). With no
    active Conversation this records nothing and never creates one.
    """
    conversation = await get_active(db, user_id)
    if conversation is None:
        return
    await append_owner_act(db, conversation.id, act)
