"""Capability tests for the bell, Progress and Whole Health reads (T3/#302).

Three domains had real user-facing data and no Assistant read: the suggestion
bell, Progress and Whole Health. These tests pin the three read Capabilities:
they answer from the same stored rows the UI shows, are owner-scoped, never write
or generate, and never reach the health shared-access/consent paths.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from app.ai.assistant import stream_turn
from app.ai.capabilities import build_default_registry
from app.ai.capabilities.contract import CapabilityContext, PermissionScope
from app.ai.llm import ChatChunk, ToolCall
from app.core.time import today as user_today
from app.domains.goals.models import Goal, GoalProgress
from app.domains.health.models import (
    HealthIssue,
    HealthOccurrence,
    HealthProfileAccess,
)
from app.domains.suggestions.models import Suggestion
from app.domains.tasks.models import Task, TaskSeries

READ_CAPABILITIES = ("suggestions.list", "progress.summary", "health.summary")


def _context(db, user, today: date | None = None) -> CapabilityContext:
    return CapabilityContext(db=db, user_id=user.id, today=today or date.today())


async def _run(db, user, name: str, payload: dict, *, today: date | None = None):
    capability = build_default_registry().get(name)
    assert capability is not None
    params = capability.input_schema.model_validate(payload)
    return await capability.run(_context(db, user, today=today), params)


async def _other_user(db, *, email: str = "other@e.com"):
    from app.core.models import User

    other = User(email=email, password_hash="x", name="Other")
    db.add(other)
    await db.flush()
    return other


# --- registration -----------------------------------------------------------


def test_the_three_reads_are_registered_as_visible_reads():
    registry = build_default_registry()

    for name in READ_CAPABILITIES:
        capability = registry.get(name)
        assert capability is not None, name
        assert capability.permission_scope is PermissionScope.read, name
        assert capability.hidden is False, name


async def test_the_reads_emit_no_view_components_or_undo(db, sample_user):
    for name in READ_CAPABILITIES:
        result = await _run(db, sample_user, name, {})
        assert result.views == [], name
        assert result.undo is None, name


# --- suggestions.list -------------------------------------------------------


def _suggestion(user_id: str, *, body: str, type_: str = "task", **fields) -> Suggestion:
    return Suggestion(
        user_id=user_id,
        type=type_,
        body_text=body,
        parsed_data=fields.pop("parsed_data", {}),
        status=fields.pop("status", "pending"),
        input_source_id=fields.pop("input_source_id", None),
        created_at=fields.pop("created_at", None),
        **fields,
    )


async def test_suggestions_list_returns_the_pending_bell(db, sample_user):
    now = datetime.now(UTC).replace(tzinfo=None)
    db.add_all(
        [
            _suggestion(
                sample_user.id,
                body="Call the dentist",
                type_="task",
                created_at=now - timedelta(minutes=5),
            ),
            _suggestion(sample_user.id, body="Book the flight", type_="task", created_at=now),
        ]
    )
    await db.flush()

    result = await _run(db, sample_user, "suggestions.list", {})

    assert result.output["count"] == 2
    titles = [item["title"] for item in result.output["items"]]
    assert titles == ["Book the flight", "Call the dentist"]  # newest first
    assert {item["type"] for item in result.output["items"]} == {"task"}
    assert all(item["created_date"] for item in result.output["items"])
    assert "Book the flight" in result.output["text"]
    assert "2 suggestions" in result.output["text"]


async def test_suggestions_list_hides_retired_types_and_resolved_check_backs(db, sample_user):
    task = Task(
        user_id=sample_user.id,
        title="Old overdue task",
        status="done",
        completed_at=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(task)
    await db.flush()
    db.add_all(
        [
            _suggestion(sample_user.id, body="Keep me", type_="task"),
            _suggestion(sample_user.id, body="Retired item", type_="coaching_candidate"),
            _suggestion(
                sample_user.id,
                body="Check back on the closed task",
                type_="coaching_check_back",
                parsed_data={"task_id": task.id},
            ),
        ]
    )
    await db.flush()

    result = await _run(db, sample_user, "suggestions.list", {})

    assert result.output["count"] == 1
    assert result.output["items"][0]["title"] == "Keep me"
    assert "Retired item" not in result.output["text"]
    assert "Check back on the closed task" not in result.output["text"]


async def test_suggestions_list_answers_an_honest_empty_bell(db, sample_user):
    result = await _run(db, sample_user, "suggestions.list", {})

    assert result.output["count"] == 0
    assert result.output["items"] == []
    assert "Nothing is waiting" in result.output["text"]


async def test_suggestions_list_is_owner_scoped(db, sample_user):
    other = await _other_user(db)
    db.add(_suggestion(other.id, body="The other user's private suggestion"))
    await db.flush()

    result = await _run(db, sample_user, "suggestions.list", {})

    assert result.output["count"] == 0
    assert "private suggestion" not in result.output["text"]


# --- progress.summary -------------------------------------------------------


async def _goal_with_week_evidence(
    db, user_id: str, *, today: date | None = None
) -> tuple[Goal, date]:
    today = today or await user_today(db, user_id)
    monday = today - timedelta(days=today.weekday())
    goal = Goal(user_id=user_id, name="Run a 10k", category="body", status="active")
    db.add(goal)
    await db.flush()
    sub_goal = Goal(
        user_id=user_id,
        name="Long runs",
        category="body",
        status="paused",
        parent_goal_id=goal.id,
    )
    db.add(sub_goal)
    await db.flush()
    elapsed = (today - monday).days
    days = [monday + timedelta(days=offset) for offset in range(min(3, elapsed + 1))]
    for offset, day in enumerate(days):
        db.add(
            GoalProgress(
                user_id=user_id,
                goal_id=goal.id,
                note="Ran 5k without stopping" if offset == 0 else f"Training day {offset}",
                sentiment=5,
                date=day,
            )
        )
    # A daily habit, done on each elapsed day up to three.
    series = TaskSeries(
        user_id=user_id,
        title="Strength session",
        freq="daily",
        interval=1,
        start_date=monday,
        goal_id=goal.id,
    )
    db.add(series)
    await db.flush()
    for day in days:
        db.add(
            Task(
                user_id=user_id,
                title="Strength session",
                status="done",
                scheduled_date=day,
                series_id=series.id,
                goal_id=goal.id,
                completed_at=datetime(day.year, day.month, day.day, 9, 0),
            )
        )
    # A one-off task done for a (paused) sub-goal rolls up into the parent.
    db.add(
        Task(
            user_id=user_id,
            title="Book the race",
            status="done",
            goal_id=sub_goal.id,
            completed_at=datetime(monday.year, monday.month, monday.day, 10, 0),
        )
    )
    await db.flush()
    return goal, monday


async def test_progress_summary_reads_the_current_week(db, sample_user):
    # Pin the user-local clock to a Thursday of a week whose first three days
    # have something done; the read still takes the default (no `week_start`) path.
    pinned_today = date(2026, 10, 29)
    goal, monday = await _goal_with_week_evidence(db, sample_user.id, today=pinned_today)

    result = await _run(db, sample_user, "progress.summary", {}, today=pinned_today)

    assert result.output["week_start"] == monday.isoformat()
    assert result.output["week_end"] == (monday + timedelta(days=6)).isoformat()
    assert result.output["goal_name"] == goal.name
    assert result.output["days_with_done"] == 3
    assert result.output["quiet_week"] is False
    assert result.output["habits_done"] == 3
    assert result.output["habits_planned"] >= 3
    done = {(item["kind"], item["title"], item["goal_name"]) for item in result.output["done"]}
    assert ("habit", "Strength session", "Run a 10k") in done
    assert ("task", "Book the race", "Long runs") in done
    assert any("Ran 5k" in note["note"] for note in result.output["notes"])
    text = result.output["text"]
    assert goal.name in text
    assert "Strength session" in text
    assert "Book the race" in text
    assert "Ran 5k without stopping" in text
    for banned in ("proof", "recovery", "focus"):
        assert banned not in text.lower()
        assert banned not in str(result.output).lower()


async def test_progress_summary_anchors_an_explicit_date_to_its_monday(db, sample_user):
    _, monday = await _goal_with_week_evidence(db, sample_user.id)
    mid_week = monday + timedelta(days=3)

    result = await _run(db, sample_user, "progress.summary", {"week_start": mid_week.isoformat()})

    assert result.output["week_start"] == monday.isoformat()


async def test_progress_summary_is_honest_about_a_quiet_week(db, sample_user):
    today = await user_today(db, sample_user.id)
    monday = today - timedelta(days=today.weekday())
    db.add(Goal(user_id=sample_user.id, name="Learn chess", category="personal", status="active"))
    await db.flush()

    result = await _run(db, sample_user, "progress.summary", {"week_start": monday.isoformat()})

    assert result.output["days_with_done"] == 0
    assert result.output["quiet_week"] is True
    assert "quiet week" in result.output["text"].lower()


async def test_progress_summary_is_honest_without_an_active_goal(db, sample_user):
    result = await _run(db, sample_user, "progress.summary", {})

    assert result.output["goal_name"] is None
    assert result.output["quiet_week"] is True
    assert "No goal" in result.output["text"]


async def test_progress_summary_is_owner_scoped(db, sample_user):
    other = await _other_user(db)
    await _goal_with_week_evidence(db, other.id)

    result = await _run(db, sample_user, "progress.summary", {})

    assert result.output["goal_name"] is None
    assert "Run a 10k" not in result.output["text"]


# --- health.summary ---------------------------------------------------------


async def _issue(db, user_id: str, *, name: str, domain: str = "physical") -> HealthIssue:
    issue = HealthIssue(
        user_id=user_id,
        domain=domain,
        display_name=name,
        normalized_name=name.lower(),
        primary_category="Pain",
    )
    db.add(issue)
    await db.flush()
    return issue


async def _occurrence(db, user_id: str, issue: HealthIssue, **fields) -> HealthOccurrence:
    occurrence = HealthOccurrence(
        user_id=user_id,
        issue_id=issue.id,
        start_date=fields.pop("start_date", date(2026, 10, 20)),
        source_type="direct",
        **fields,
    )
    db.add(occurrence)
    await db.flush()
    return occurrence


async def test_health_summary_reads_open_issues_and_recent_occurrences(db, sample_user):
    today = await user_today(db, sample_user.id)
    issue = await _issue(db, sample_user.id, name="Headache")
    await _occurrence(
        db,
        sample_user.id,
        issue,
        start_date=today - timedelta(days=2),
        end_date=today - timedelta(days=1),
        severity=6,
        note="Private therapy detail that must not be restated",
        user_context="Private context that must not be restated",
    )
    # An old occurrence outside the 30-day window is not part of the summary.
    await _occurrence(db, sample_user.id, issue, start_date=today - timedelta(days=60))

    result = await _run(db, sample_user, "health.summary", {})

    assert result.output["open_issue_count"] == 1
    issue_read = result.output["issues"][0]
    assert issue_read["name"] == "Headache"
    assert issue_read["domain"] == "physical"
    assert issue_read["status"] == "open"
    assert issue_read["occurrence_count"] == 1
    assert issue_read["recent_occurrences"][0]["severity"] == 6
    assert (
        issue_read["recent_occurrences"][0]["start_date"] == (today - timedelta(days=2)).isoformat()
    )
    assert "Headache" in result.output["text"]
    # The read summarises state; it never restates medically sensitive notes.
    assert "Private therapy detail" not in result.output["text"]
    assert "Private context" not in result.output["text"]


async def test_health_summary_leaves_out_resolved_issues(db, sample_user):
    resolved = await _issue(db, sample_user.id, name="Sprained ankle")
    resolved.status = "resolved"
    await db.flush()
    await _occurrence(
        db, sample_user.id, resolved, start_date=(await user_today(db, sample_user.id))
    )

    result = await _run(db, sample_user, "health.summary", {})

    assert result.output["open_issue_count"] == 0
    assert "Sprained ankle" not in result.output["text"]


async def test_health_summary_answers_an_honest_empty_record(db, sample_user):
    result = await _run(db, sample_user, "health.summary", {})

    assert result.output["open_issue_count"] == 0
    assert result.output["issues"] == []
    assert "No open health issues" in result.output["text"]


async def test_health_summary_is_owner_only_and_ignores_access_grants(db, sample_user):
    other = await _other_user(db, email="granted@e.com")
    today = await user_today(db, sample_user.id)
    issue = await _issue(db, other.id, name="Migraine")
    await _occurrence(db, other.id, issue, start_date=today)
    # The other user has granted this user access to their health profile: the
    # owner-only Assistant read must still not reach it.
    db.add(
        HealthProfileAccess(
            owner_user_id=other.id,
            member_user_id=sample_user.id,
            role="viewer",
            status="active",
            accepted_at=datetime.now(UTC).replace(tzinfo=None),
        )
    )
    await db.flush()

    result = await _run(db, sample_user, "health.summary", {})

    assert result.output["open_issue_count"] == 0
    assert "Migraine" not in result.output["text"]


# --- read-only proof --------------------------------------------------------


async def test_reads_never_write_or_generate(db, sample_user, monkeypatch):
    from app.domains.health import service as health_service
    from app.domains.suggestions import service as suggestions_service

    def boom(*args, **kwargs):
        raise AssertionError("a read triggered a write/generation seam")

    for module, name in (
        (suggestions_service, "approve_suggestion"),
        (suggestions_service, "dismiss_suggestion"),
        (suggestions_service, "create_suggestion"),
        (suggestions_service, "generate_goal_nudges"),
        (health_service, "create_occurrence"),
        (health_service, "update_occurrence"),
        (health_service, "delete_occurrence"),
        (health_service, "update_issue"),
    ):
        monkeypatch.setattr(module, name, boom, raising=False)

    today = await user_today(db, sample_user.id)
    db.add(_suggestion(sample_user.id, body="Waiting item"))
    issue = await _issue(db, sample_user.id, name="Headache")
    await _occurrence(db, sample_user.id, issue, start_date=today)
    await _goal_with_week_evidence(db, sample_user.id)

    results = [
        await _run(db, sample_user, "suggestions.list", {}),
        await _run(db, sample_user, "progress.summary", {}),
        await _run(db, sample_user, "health.summary", {}),
    ]

    assert all(result.output["text"] for result in results)


async def test_reads_do_not_write_actions_or_mutate_rows(db, sample_user):
    from sqlalchemy import func, select

    from app.domains.assistant_actions.models import AssistantAction
    from app.domains.suggestions.models import Suggestion as SuggestionModel

    db.add(_suggestion(sample_user.id, body="Waiting item"))
    issue = await _issue(db, sample_user.id, name="Headache")
    await _occurrence(db, sample_user.id, issue, start_date=await user_today(db, sample_user.id))
    await db.flush()
    before = (await db.execute(select(func.count()).select_from(SuggestionModel))).scalar_one()

    await _run(db, sample_user, "suggestions.list", {})
    await _run(db, sample_user, "progress.summary", {})
    await _run(db, sample_user, "health.summary", {})

    after = (await db.execute(select(func.count()).select_from(SuggestionModel))).scalar_one()
    assert after == before
    actions = (await db.execute(select(func.count()).select_from(AssistantAction))).scalar_one()
    assert actions == 0
    await db.refresh(issue)
    assert issue.status == "open"


# --- live turns (scripted) --------------------------------------------------


class _ToolCallingLLM:
    """Scripted model: calls one tool, then answers; records the tool results."""

    def __init__(self, tool_name: str, arguments: dict, answer: str = "Here is what I found."):
        self.tool_name = tool_name
        self.arguments = arguments
        self.answer = answer
        self.tool_result_contents: list[str] = []

    async def stream_chat(self, messages, system_prompt=None, tools=None):
        for message in messages:
            if message.get("role") == "tool":
                self.tool_result_contents.append(message.get("content") or "")
        if not self.tool_result_contents:
            yield ChatChunk(
                tool_call=ToolCall(id="call_1", name=self.tool_name, arguments=self.arguments)
            )
        else:
            yield ChatChunk(text=self.answer)


async def _scripted_turn(db, user, tool_name, arguments, answer="Here is what I found."):
    llm = _ToolCallingLLM(tool_name, arguments, answer)
    events = [
        event async for event in stream_turn(db, user.id, answer, llm, build_default_registry())
    ]
    assert events[-1].type == "done"
    assert llm.tool_result_contents, "the scripted turn did not receive a tool result"
    return "\n".join(llm.tool_result_contents)


async def test_turn_answers_whats_waiting_for_me(db, sample_user):
    db.add(_suggestion(sample_user.id, body="Call the dentist"))
    await db.flush()

    tool_result = await _scripted_turn(db, sample_user, "suggestions__list", {})

    assert "Call the dentist" in tool_result


async def test_turn_answers_how_did_this_week_go(db, sample_user):
    goal, _ = await _goal_with_week_evidence(db, sample_user.id)

    tool_result = await _scripted_turn(db, sample_user, "progress__summary", {})

    assert goal.name in tool_result
    assert "Ran 5k without stopping" in tool_result


async def test_turn_answers_how_are_my_health_issues(db, sample_user):
    issue = await _issue(db, sample_user.id, name="Headache")
    await _occurrence(db, sample_user.id, issue, start_date=await user_today(db, sample_user.id))

    tool_result = await _scripted_turn(db, sample_user, "health__summary", {})

    assert "Headache" in tool_result


async def test_progress_summary_defaults_to_the_goal_the_goals_page_opens_on(db, sample_user):
    # The Goals page opens on the first active top-level goal; the summary must
    # read that same goal, not a later parent that happens to have children.
    first = Goal(
        user_id=sample_user.id,
        name="Read 12 books",
        category="mind",
        status="active",
        created_at=datetime(2026, 1, 1, 9, 0),
    )
    db.add(first)
    await db.flush()
    parent = Goal(
        user_id=sample_user.id,
        name="Run a half",
        category="body",
        status="active",
        created_at=datetime(2026, 2, 1, 9, 0),
    )
    db.add(parent)
    await db.flush()
    db.add(
        Goal(
            user_id=sample_user.id,
            name="Base mileage",
            category="body",
            status="active",
            parent_goal_id=parent.id,
            created_at=datetime(2026, 2, 2, 9, 0),
        )
    )
    await db.flush()

    result = await _run(db, sample_user, "progress.summary", {})

    assert result.output["goal_name"] == "Read 12 books"
