# Planner control

Labels: `wayfinder:grilling`
Status: closed
Blocked by: Session lifecycle

## Question

Where does a low-friction focus timer live?

## Resolution

Use the approved Option 1. Planner header shows `Start focus` only when there is no running session. A running session renders as a pale-gold `Focus session` block from its start to the current local time, with a quiet elapsed clock and one `End` control inside it. Its height grows client-side; no network request happens per tick.

Loading Planner again resumes the session from the returned in-progress block. The selected day remains the session's local start date. Other days do not show a running control for it.
