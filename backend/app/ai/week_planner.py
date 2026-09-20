import json
import logging
from dataclasses import dataclass

from app.ai.llm import LLMClient
from app.ai.runner import LLMTask, Prompt
from app.ai.schemas import WeekPlanResult
from app.domains.tasks.schemas import InsightResponse

logger = logging.getLogger(__name__)

PLAN_SYSTEM = (
    "You are Jarvis, a personal life coach AI. "
    "Distribute the user's backlog tasks across the coming week.\n\n"
    "Scheduling heuristics:\n"
    "- Due-date tasks MUST be scheduled before their deadline\n"
    "- High-priority tasks (1-2) earlier in the week\n"
    "- Spread effort categories across days — don't cluster all 'admin' or 'deep_work' on one day\n"
    "- Respect estimated_minutes — don't overload a day beyond ~6 hours of task time\n"
    "- Leave Sat/Sun lighter unless the user has weekend-appropriate tasks\n"
    "- Mix effort levels within each day — pair a heavy task with light ones\n"
    "- Factor in the insights provided — they highlight patterns the user may not notice\n\n"
    'Return JSON: {week_summary: "one paragraph explaining your approach", '
    "arrangements: [{task_id, suggested_date (YYYY-MM-DD), "
    "suggested_time (HH:MM or null), reasoning}]}\n"
    "Only include tasks you are scheduling. Skip tasks that are better left in the backlog."
)


def _format_insights(insights: list[InsightResponse]) -> str:
    if not insights:
        return "No notable patterns this week."
    lines = []
    for i in insights:
        line = f"- [{i.severity}] {i.message}"
        if i.detail:
            line += f" ({i.detail})"
        lines.append(line)
    return "\n".join(lines)


@dataclass(frozen=True)
class _WeekPlanInput:
    backlog_tasks: list[dict]
    already_scheduled: list[dict]
    week_start: str
    insights: list[InsightResponse]
    calendar_events: list[dict] | None


def _render_week_plan(payload: _WeekPlanInput) -> Prompt:
    backlog_block = json.dumps(payload.backlog_tasks, indent=2)
    scheduled_block = (
        json.dumps(payload.already_scheduled, indent=2)
        if payload.already_scheduled
        else "Nothing scheduled yet."
    )
    calendar_block = (
        json.dumps(payload.calendar_events, indent=2)
        if payload.calendar_events
        else "No calendar data available."
    )
    insights_block = _format_insights(payload.insights)

    user_msg = (
        f"Week starting: {payload.week_start}\n\n"
        f"Calendar blocks this week:\n{calendar_block}\n\n"
        f"Insights about this user's week:\n{insights_block}\n\n"
        f"Factor these into your scheduling decisions.\n\n"
        f"Backlog tasks to schedule:\n{backlog_block}\n\n"
        f"Already scheduled this week:\n{scheduled_block}"
    )
    return Prompt(system=PLAN_SYSTEM, user=user_msg)


_PLAN_WEEK = LLMTask(render=_render_week_plan, response_model=WeekPlanResult)


class WeekPlanner:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def plan(
        self,
        backlog_tasks: list[dict],
        already_scheduled: list[dict],
        week_start: str,
        insights: list[InsightResponse],
        calendar_events: list[dict] | None = None,
    ) -> dict:
        if not backlog_tasks:
            return {"week_summary": "No backlog tasks to schedule.", "arrangements": []}

        logger.info("Week plan starting backlog=%d insights=%d", len(backlog_tasks), len(insights))
        result = await _PLAN_WEEK.run(
            self.llm,
            _WeekPlanInput(
                backlog_tasks=backlog_tasks,
                already_scheduled=already_scheduled,
                week_start=week_start,
                insights=insights,
                calendar_events=calendar_events,
            ),
        )
        logger.info(
            "Week plan complete arrangements=%d summary_len=%d",
            len(result.arrangements),
            len(result.week_summary),
        )
        return {
            "week_summary": result.week_summary,
            "arrangements": [a.model_dump() for a in result.arrangements],
        }
