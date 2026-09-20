import json
import logging
from dataclasses import dataclass

from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt
from app.ai.schemas import FullExtractionResult

logger = logging.getLogger(__name__)

DECOMPOSE_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Look at the user's active goals and suggest concrete, actionable tasks "
    "that would move each goal forward this week.\n\n"
    "Rules:\n"
    "- Only suggest tasks that are small and completable (under 2 hours)\n"
    "- Do NOT suggest tasks that already exist (see existing tasks list)\n"
    "- Consider recent progress — if the user is actively working on a goal, "
    "suggest the next step. If a goal has been idle, suggest a re-entry step.\n"
    "- Each task must have: type='task', body_text, parsed_data with "
    "{priority, estimated_minutes, effort_level, effort_category, ai_reasoning}, "
    "goal_id, and confidence (a number from 0.0 to 1.0).\n"
    "- effort_level: 'light', 'medium', 'heavy'\n"
    "- effort_category: 'deep_work', 'errand', 'admin', 'creative', 'social', 'exercise'\n"
    "- Suggest 1-3 tasks per goal, fewer if the goal is well-served by existing tasks.\n"
    "- Return JSON: {items: [...]}\n"
    "- If no tasks are needed, return {items: []}"
)


@dataclass(frozen=True)
class _DecomposeInput:
    goals: list[dict]
    existing_tasks: list[dict]
    recent_progress: list[dict]


def _render_decompose(payload: _DecomposeInput) -> Prompt:
    goals_block = json.dumps(payload.goals, indent=2)
    tasks_block = (
        json.dumps(payload.existing_tasks, indent=2)
        if payload.existing_tasks
        else "No existing tasks."
    )
    progress_block = (
        json.dumps(payload.recent_progress, indent=2)
        if payload.recent_progress
        else "No recent progress."
    )

    user_msg = (
        f"Active goals:\n{goals_block}\n\n"
        f"Existing tasks for these goals:\n{tasks_block}\n\n"
        f"Recent goal progress (last 2 weeks):\n{progress_block}"
    )
    return Prompt(system=DECOMPOSE_SYSTEM, user=user_msg)


_DECOMPOSE = LLMTask(render=_render_decompose, response_model=FullExtractionResult)


class GoalDecomposer:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def decompose(
        self,
        goals: list[dict],
        existing_tasks: list[dict],
        recent_progress: list[dict],
    ) -> FullExtractionResult:
        logger.info("Goal decomposition starting goals=%d", len(goals))
        result = await _DECOMPOSE.run(
            self.llm,
            _DecomposeInput(
                goals=goals,
                existing_tasks=existing_tasks,
                recent_progress=recent_progress,
            ),
        )
        logger.info("Goal decomposition complete items=%d", len(result.items))
        return result
