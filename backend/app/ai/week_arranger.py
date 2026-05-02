import json
import logging

from app.ai.llm import LiteLLMClient

logger = logging.getLogger(__name__)

ARRANGE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Distribute the user's backlog tasks across the coming week.\n\n"
    "Scheduling heuristics:\n"
    "- Due-date tasks MUST be scheduled before their deadline\n"
    "- High-priority tasks (1-2) earlier in the week\n"
    "- Spread effort categories across days — don't cluster all 'admin' or 'deep_work' on one day\n"
    "- Respect estimated_minutes — don't overload a day beyond ~6 hours of task time\n"
    "- Leave Sat/Sun lighter unless the user has weekend-appropriate tasks\n"
    "- Mix effort levels within each day — pair a heavy task with light ones\n\n"
    "Return JSON: {arrangements: [{task_id, suggested_date (YYYY-MM-DD), "
    "suggested_time (HH:MM or null), reasoning}]}\n"
    "Only include tasks you are scheduling. Skip tasks that are better left in the backlog."
)


class WeekArranger:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def arrange(
        self,
        backlog_tasks: list[dict],
        already_scheduled: list[dict],
        week_start: str,
    ) -> dict:
        if not backlog_tasks:
            return {"arrangements": []}

        backlog_block = json.dumps(backlog_tasks, indent=2)
        scheduled_block = (
            json.dumps(already_scheduled, indent=2)
            if already_scheduled
            else "Nothing scheduled yet."
        )

        user_msg = (
            f"Week starting: {week_start}\n\n"
            f"Backlog tasks to schedule:\n{backlog_block}\n\n"
            f"Already scheduled this week:\n{scheduled_block}"
        )

        logger.info("Week arrangement starting backlog=%d", len(backlog_tasks))
        from app.ai.schemas import WeekArrangementResult

        result = await self.llm.complete(
            user_msg, response_model=WeekArrangementResult, system_prompt=ARRANGE_SYSTEM
        )
        logger.info("Week arrangement complete arrangements=%d", len(result.arrangements))
        return {"arrangements": [a.model_dump() for a in result.arrangements]}
