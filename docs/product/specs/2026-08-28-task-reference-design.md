# Task references

## Intent

Give each task a short, stable reference that a user can say or type without exposing its UUID.

## Design

`tasks.reference_number` is a positive integer, unique per `user_id`. New users begin at 1000; new tasks receive the next value for that user. The UI renders it as `#<number>`, so IDs have four digits until a user creates more than 9,000 tasks, then naturally become five digits. UUID task IDs remain unchanged for routes and relations.

Existing tasks are backfilled per user in creation order. The field is API output only: clients cannot set or edit it. Task cards and task details show the same reference.

## Validation

The database enforces `(user_id, reference_number)` uniqueness. Tests cover assignment, user scoping, API serialization, and the visible task-card reference.

## Non-goals

This does not add lookup-by-reference endpoints or change Telegram command parsing.
