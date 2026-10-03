# Snooze semantics

Labels: `wayfinder:grilling`
Status: closed

## Question

Does Snooze merely defer the reminder, or does it reschedule the planner slot and its focus check-in?

## Resolution

Snooze moves the slot's start and end 10 minutes later, preserving its duration, then schedules another start notification for the shifted start. A focus slot's end check-in follows its new end time.
