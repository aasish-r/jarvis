import json
import logging
from dataclasses import dataclass

from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt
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


@dataclass(frozen=True)
class _TaskParseInput:
    text: str
    goals: list[dict] | None
    today: str | None


def _render_task_parse(payload: _TaskParseInput) -> Prompt:
    goals_block = json.dumps(payload.goals, indent=2) if payload.goals else "No active goals."
    today_str = payload.today or "not specified"
    user_msg = (
        f"Today's date: {today_str}\nUser's active goals:\n{goals_block}\n\n"
        f"Task input: {payload.text}"
    )
    return Prompt(system=TASK_PARSE_SYSTEM, user=user_msg)


def _audit_task_parse(payload: _TaskParseInput, result: ParsedTask) -> ParsedTask:
    life_area = _life_area_from_goals(result.goal_id, payload.goals)
    return result.model_copy(update={"life_area": life_area})


_PARSE_TASK = LLMTask(
    render=_render_task_parse,
    response_model=ParsedTask,
    audit=_audit_task_parse,
)


class TaskParser:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def parse(
        self,
        text: str,
        goals: list[dict] | None = None,
        today: str | None = None,
    ) -> ParsedTask:
        logger.info("Parsing task text_len=%d", len(text))
        result = await _PARSE_TASK.run(
            self.llm, _TaskParseInput(text=text, goals=goals, today=today)
        )
        logger.info("Task parsed title=%s", result.title)
        return result
