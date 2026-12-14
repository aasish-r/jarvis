"""The owner's focus-session changes made in the app, as hidden history (#579).

The REST routes behind the top-bar chip, the Focus page and the Android app
change a focus session outside chat. Without a trace, a later turn sees its own
earlier "your session ends at 04:06" next to a planner that says it ended at
03:42, and calls itself wrong. Each route records one hidden ``owner_act`` row
(the FIX-J pattern, #577) in the owner's active Conversation, if there is one;
it never creates a Conversation. Chat capabilities call the service directly, so
they record nothing here: their call is already in the history.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import user_tz
from app.domains.conversation.service import append_owner_act, get_active
from app.domains.planner.models import TimeBlock


async def _on_what(db: AsyncSession, block: TimeBlock) -> str:
    """ " on 'Write report'" when tasks are attached, else nothing."""
    await db.refresh(block, ["tasks"])
    titles = [f"'{task.title}'" for task in block.tasks]
    return f" on {', '.join(titles)}" if titles else ""


async def record_focus_act(db: AsyncSession, user_id: str, block: TimeBlock, verb: str) -> None:
    """Append "[In the app] I <verb> the focus session…" with local times.

    ``verb`` is ``started``, ``finished`` or ``cancelled``. A block that is not a
    focus session records nothing.
    """
    if block.block_type != "focus":
        return
    conversation = await get_active(db, user_id)
    if conversation is None:
        return
    tz = await user_tz(db, user_id)

    def clock(value) -> str:
        return value.astimezone(tz).strftime("%H:%M")

    what = await _on_what(db, block)
    if verb == "started":
        act = f"I started a focus session{what} at {clock(block.starts_at)}."
    elif verb == "finished":
        ended = block.ends_at or block.starts_at
        act = (
            f"I finished the focus session{what} at {clock(ended)} "
            f"(it began at {clock(block.starts_at)})."
        )
    else:
        act = f"I cancelled the planned focus session{what} at {clock(block.starts_at)}."
    await append_owner_act(db, conversation.id, act)
