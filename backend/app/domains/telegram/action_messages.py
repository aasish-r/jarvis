"""Format an action-dispatch result dict into a user-facing confirmation message."""


def format_action_confirmation(detail: dict) -> str:
    action = detail.get("action")
    title = detail.get("title", "task")
    if action == "complete":
        return f"✓ Marked done: <b>{title}</b>"
    if action == "skip":
        reason = detail.get("reason")
        suffix = f" (reason: {reason})" if reason else ""
        return f"⏭ Skipped: <b>{title}</b>{suffix}"
    if action == "defer":
        until = detail.get("defer_until")
        return f"→ Deferred to {until}: <b>{title}</b>" if until else f"→ Deferred: <b>{title}</b>"
    if action == "schedule":
        sd = detail.get("schedule_date")
        st = detail.get("schedule_time")
        when = f"{sd} {st}" if st else sd
        return f"📅 Scheduled: <b>{title}</b> at {when}"
    if action == "comment":
        return f"📎 Added to: <b>{title}</b>"
    return f"Updated: <b>{title}</b>"
