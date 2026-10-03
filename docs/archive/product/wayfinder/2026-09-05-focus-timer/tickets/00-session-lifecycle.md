# Session lifecycle

Labels: `wayfinder:grilling`
Status: closed

## Question

What survives refresh, and how does a timer become a finished Planner slot?

## Resolution

Starting creates one `focus` `TimeBlock` for the authenticated user with generated title `Focus session`, `status="in_progress"`, `starts_at=now`, and `ends_at=null`. A partial unique database constraint prevents a second in-progress block for the same user. Starting again returns 409 with the existing block so every client resumes it.

Finishing is an idempotency-safe action for that user's in-progress block: set `ends_at=now`, change status to `done`, and return the block. The server, never the browser, determines both timestamps. In-progress blocks do not schedule slot notifications or an end reminder.
