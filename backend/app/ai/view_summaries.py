"""The phone's generic card for a View Component.

The Android app has native cards for a few views and renders every other View
Reference as one summary card. The server builds that card's content so the
phone carries no per-view code. A summary is computed from the View Reference's
params at serialization time (never stored) and never raises: anything it
cannot read becomes the default card with an "Open on web" action.

Wire shape (``summary`` on a serialized View Reference)::

    {"title": str, "figure": str | None, "line": str | None,
     "sparkline": list[float] | None,
     "actions": [{"label": str, "kind": "message" | "open", "target": str}]}  # 0..3
"""

from collections.abc import Callable
from datetime import date
from typing import Any

from app.domains.finance.money import format_inr

MAX_ACTIONS = 3
MAX_SPARKLINE = 30

# The web page that shows each view (the phone opens it for "Open on web").
_WEB_PATHS: dict[str, str] = {
    "tasks.list": "/tasks",
    "tasks.board": "/tasks",
    "tasks.backlog": "/tasks",
    "tasks.today": "/",
    "tasks.whiteboard": "/tasks",
    "fitness.weight_trend": "/health",
    "fitness.deficit": "/health",
    "nutrition.log": "/health",
    "sleep.summary": "/health",
    "planner.sessionResolution": "/planner",
    "planner.dayCalendar": "/planner",
    "goals.list": "/goals",
    "memory.list": "/settings",
    "notes.list": "/notes",
    "coaching.planVsActual": "/planner",
    "finance.overview": "/money",
    "finance.trends": "/money",
    "finance.review": "/money",
    "finance.renewal": "/money",
}

Summary = dict[str, Any]


def _open(component_id: str) -> dict[str, str]:
    return {"label": "Open on web", "kind": "open", "target": _WEB_PATHS.get(component_id, "/")}


def _message(label: str, target: str) -> dict[str, str]:
    return {"label": label, "kind": "message", "target": target}


def _card(
    title: str,
    figure: str | None = None,
    line: str | None = None,
    sparkline: list[float] | None = None,
    actions: list[dict[str, str]] | None = None,
) -> Summary:
    return {
        "title": title,
        "figure": figure,
        "line": line,
        "sparkline": sparkline[-MAX_SPARKLINE:] if sparkline else None,
        "actions": actions or [],
    }


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" + ("" if count == 1 else "s")


def _num(value: float, digits: int = 1) -> str:
    return f"{value:,.{digits}f}".rstrip("0").rstrip(".") if digits else f"{value:,.0f}"


# --- builders: (title, params) -> (figure, line, sparkline, extra actions) -----


def _weight_trend(title: str, params: dict) -> Summary:
    points = [p for p in params.get("points") or [] if isinstance(p.get("weight_kg"), int | float)]
    actions = [_message("Log weight", "Log my weight: "), _open("fitness.weight_trend")]
    if not points:
        return _card(
            title,
            figure="No weight logged",
            line="Log your weight to start a trend",
            actions=actions,
        )
    latest = points[-1]
    line = None
    if len(points) > 1:
        latest_day = date.fromisoformat(latest["date"])
        week_ago = [p for p in points if (latest_day - date.fromisoformat(p["date"])).days >= 7]
        ref, label = (week_ago[-1], "this week") if week_ago else (points[0], "since the first log")
        delta = round(latest["weight_kg"] - ref["weight_kg"], 1)
        if delta == 0:
            line = f"No change {label}"
        else:
            line = f"{'Up' if delta > 0 else 'Down'} {_num(abs(delta))} kg {label}"
    return _card(
        title,
        figure=f"{_num(latest['weight_kg'])} kg",
        line=line,
        sparkline=[float(p["weight_kg"]) for p in points],
        actions=actions,
    )


def _deficit(title: str, params: dict) -> Summary:
    summary = params.get("summary") or {}
    total = summary["total_kcal"]
    fat = summary.get("fat_kg")
    return _card(
        title,
        figure=f"{total:,.0f} kcal",
        line=f"About {_num(fat)} kg of fat" if fat else None,
        actions=[_message("Log workout", "Log my workout: "), _open("fitness.deficit")],
    )


def _nutrition_log(title: str, params: dict) -> Summary:
    meals = [m for m in params.get("meals") or [] if not m.get("is_skipped")]
    total = sum(m.get("total_kcal") or 0 for m in meals)
    if not meals:
        return _card(
            title,
            figure="No meals logged",
            line="Nothing logged yet",
            actions=[_message("Log meal", "Log a meal: "), _open("nutrition.log")],
        )
    return _card(
        title,
        figure=f"{total:,.0f} kcal",
        line=_plural(len(meals), "meal") + " logged",
        actions=[_message("Log meal", "Log a meal: "), _open("nutrition.log")],
    )


def _sleep(title: str, params: dict) -> Summary:
    logs = params.get("logs") or []
    scores = [lg["quality_score"] for lg in logs if lg.get("quality_score")]
    line = f"Quality {_num(sum(scores) / len(scores))} out of 5" if scores else None
    if not logs:
        return _card(
            title,
            figure="No sleep logged",
            line="Nothing logged in the last 7 nights",
            actions=[_message("Log sleep", "Log my sleep: "), _open("sleep.summary")],
        )
    return _card(
        title,
        figure=_plural(len(logs), "night"),
        line=line,
        actions=[_message("Log sleep", "Log my sleep: "), _open("sleep.summary")],
    )


def _goals(title: str, params: dict) -> Summary:
    goals = params["goals"]
    active = [g for g in goals if g.get("status") == "active"]
    if not goals:
        return _card(
            title, figure="No goals yet", line="Set one to start", actions=[_open("goals.list")]
        )
    return _card(
        title,
        figure=_plural(len(goals), "goal"),
        line=f"{len(active)} active" if active else None,
        actions=[_open("goals.list")],
    )


def _memory(title: str, params: dict) -> Summary:
    if not int(params["total"]):
        return _card(
            title,
            figure="Nothing remembered yet",
            line="Facts you tell me will show up here",
            actions=[_open("memory.list")],
        )
    return _card(
        title, figure=_plural(int(params["total"]), "fact"), actions=[_open("memory.list")]
    )


def _notes(title: str, params: dict) -> Summary:
    notes = params["notes"]
    if not notes:
        return _card(
            title,
            figure="No notes yet",
            line="Nothing saved so far",
            actions=[_message("Add a note", "Add a note: "), _open("notes.list")],
        )
    return _card(
        title,
        figure=_plural(len(notes), "note"),
        line=notes[0]["title"] if notes else None,
        actions=[_message("Add a note", "Add a note: "), _open("notes.list")],
    )


def _trends(title: str, params: dict) -> Summary:
    total = int(params["current_month_total_minor"])
    if total <= 0:
        return _card(
            title,
            figure="No spending yet",
            line="Nothing spent this month",
            actions=[_open("finance.trends")],
        )
    months = [m["total_minor"] / 100 for m in params.get("total") or []]
    heads = params.get("by_head") or []
    top = max(heads, key=lambda h: h["total_minor"], default=None)
    line = f"Biggest: {top['name']}" if top and top["total_minor"] > 0 else None
    return _card(
        title,
        figure=format_inr(total),
        line=line,
        sparkline=months,
        actions=[_open("finance.trends")],
    )


def _renewal(title: str, params: dict) -> Summary:
    bill = params["bill"]
    days = params.get("days_until")
    line = None
    if isinstance(days, int):
        line = "Renews today" if days == 0 else f"Renews in {_plural(days, 'day')}"
    return _card(
        title,
        figure=format_inr(int(bill["amount_minor"])),
        line=line,
        actions=[_open("finance.renewal")],
    )


def _session_resolution(title: str, params: dict) -> Summary:
    block = params["block"]
    count = len(block.get("tasks") or [])
    return _card(
        block["title"] if block.get("title") else title,
        line=f"{_plural(count, 'task')} in this session" if count else "No tasks in this session",
        actions=[_open("planner.sessionResolution")],
    )


def _day_label(iso: str) -> str:
    return f"{date.fromisoformat(iso[:10]):%d %b}".lstrip("0")


def _overview(title: str, params: dict) -> Summary:
    line = f"until {_day_label(params['window']['end'])}"
    bills = [b for b in params.get("bills") or [] if b.get("state", "due") != "paid"]
    if bills:
        first = min(bills, key=lambda b: b["due_on"])
        line += f" · {first['name']} due {_day_label(first['due_on'])}"
    return _card(title, figure=format_inr(int(params["available_minor"])), line=line)


def _review(title: str, params: dict) -> Summary:
    txn = params["transaction"]
    who = txn.get("merchant") or txn.get("title")
    line = params.get("question") or (f"Needs a look: {who}" if who else "Needs a look")
    return _card(title, figure=format_inr(int(txn["amount_minor"])), line=line)


def _suggestion(title: str, params: dict) -> Summary:
    return _card(
        title,
        line=params["body_text"],
        actions=[_open("suggestions.review")],
    )


def _weekday_label(iso: str) -> str:
    """ "Sun 13 Dec": a date as a person says it (the day is already the owner's local day)."""
    day = date.fromisoformat(str(iso)[:10])
    return f"{day:%a} {day.day} {day:%b}"


def _day_calendar(title: str, params: dict) -> Summary:
    # The params carry only the day, so the card names it; the blocks are on the web page.
    return _card(
        title or "Your day",
        figure=_weekday_label(params["date"]),
        line="Your blocks and tasks for the day",
        actions=[_open("planner.dayCalendar")],
    )


def _hours(minutes: int) -> str:
    hours, rest = divmod(max(minutes, 0), 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def _plan_vs_actual(title: str, params: dict) -> Summary:
    day = _weekday_label(params["date"])
    planned = params.get("planned_items")
    if not isinstance(planned, int):
        return _card(title, figure=day, actions=[_open("coaching.planVsActual")])
    done = int(params.get("done_items") or 0)
    line = f"{done} of {planned} done"
    minutes = params.get("planned_minutes")
    if isinstance(minutes, int) and minutes > 0:
        line += f" · {_hours(minutes)} planned"
    return _card(
        title,
        figure=f"{done}/{planned} done" if planned else "Nothing planned",
        line=f"{day} · {line}" if planned else day,
        actions=[_open("coaching.planVsActual")],
    )


# tasks.whiteboard and the task views self-fetch or carry no data worth a
# figure here, so they use the default card.
_BUILDERS: dict[str, Callable[[str, dict], Summary]] = {
    "fitness.weight_trend": _weight_trend,
    "fitness.deficit": _deficit,
    "nutrition.log": _nutrition_log,
    "sleep.summary": _sleep,
    "goals.list": _goals,
    "memory.list": _memory,
    "notes.list": _notes,
    "finance.overview": _overview,
    "finance.review": _review,
    "finance.trends": _trends,
    "finance.renewal": _renewal,
    "planner.sessionResolution": _session_resolution,
    "planner.dayCalendar": _day_calendar,
    "coaching.planVsActual": _plan_vs_actual,
    "suggestions.review": _suggestion,
}


def _default(component_id: str, title: str) -> Summary:
    return _card(title, actions=[_open(component_id)])


def summarize_view(view: dict) -> Summary:
    """The generic phone card for a serialized View Reference. Pure; never raises."""
    component_id = ""
    title = ""
    try:
        component_id = str(view.get("component_id") or "")
        title = str(view.get("title") or "")
        params = view.get("params")
        builder = _BUILDERS.get(component_id)
        if builder is None or not isinstance(params, dict) or not params:
            return _default(component_id, title)
        summary = builder(title, params)
        actions = summary["actions"]
        if not any(a["kind"] == "open" for a in actions):
            actions.append(_open(component_id))
        # Keep "Open on web" last and cap the list.
        opens = [a for a in actions if a["kind"] == "open"][:1]
        rest = [a for a in actions if a["kind"] != "open"][: MAX_ACTIONS - 1]
        summary["actions"] = rest + opens
        return summary
    except Exception:  # noqa: BLE001 - a summary must never break the conversation
        return _default(component_id, title)


def with_summary(view: dict) -> dict:
    """A copy of a serialized View Reference carrying its ``summary``."""
    return {**view, "summary": summarize_view(view)}
