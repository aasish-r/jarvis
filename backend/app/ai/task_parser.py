import json
import logging

from app.ai.llm import LiteLLMClient
from app.ai.schemas import ParsedTask

logger = logging.getLogger(__name__)

TASK_PARSE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Parse the user's natural language input into a structured task.\n\n"
    "Return JSON with:\n"
    "- title: clean task title (imperative form)\n"
    "- priority: 1-5 (1=urgent, 5=someday). Default 3.\n"
    "- due_date: YYYY-MM-DD or null\n"
    "- scheduled_date: YYYY-MM-DD or null (when to do it)\n"
    "- scheduled_time: HH:MM or null\n"
    "- estimated_minutes: integer or null. Infer from context: "
    "'call' → 15, 'research' → 60, 'draft' → 45, 'meeting' → 30, 'buy' → 30. "
    "If user specifies (e.g. '~2hr'), use that.\n"
    "- effort_level: 'light', 'medium', or 'heavy'\n"
    "- effort_category: one of 'deep_work', 'errand', 'admin', 'creative', 'social', 'exercise'\n"
    "- goal_id: if the task clearly relates to a user goal, include the goal id. Otherwise null.\n"
    "- life_area: 'work' or 'personal'. If a matching goal has a life_area, use it.\n"
    "- ai_reasoning: brief explanation of how you parsed the input\n\n"
    "Today's date context will be provided. Use it for relative dates ('tomorrow', 'next week')."
)


def _normalize_life_area(value: str | None) -> str:
    if value in {"work", "personal"}:
        return value
    return "personal"


def _life_area_from_goals(goal_id: str | None, goals: list[dict] | None) -> str:
    if goal_id and goals:
        for goal in goals:
            if goal.get("id") == goal_id:
                return _normalize_life_area(goal.get("life_area"))
    return "personal"


class TaskParser:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def parse(
        self,
        text: str,
        goals: list[dict] | None = None,
        today: str | None = None,
    ) -> ParsedTask:
        goals_block = json.dumps(goals, indent=2) if goals else "No active goals."
        today_str = today or "not specified"

        user_msg = (
            f"Today's date: {today_str}\nUser's active goals:\n{goals_block}\n\nTask input: {text}"
        )
        logger.info("Parsing task text_len=%d", len(text))
        result = await self.llm.complete(
            user_msg, response_model=ParsedTask, system_prompt=TASK_PARSE_SYSTEM
        )
        life_area = _life_area_from_goals(result.goal_id, goals)
        result = result.model_copy(update={"life_area": life_area})
        logger.info("Task parsed title=%s", result.title)
        return result
