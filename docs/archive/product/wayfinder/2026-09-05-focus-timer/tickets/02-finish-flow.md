# Finish flow

Labels: `wayfinder:grilling`
Status: closed
Blocked by: Session lifecycle

## Question

What happens after ending a no-details focus session?

## Resolution

`End` first persists the actual end timestamp and done status. Planner immediately opens the existing compact slot editor anchored to the finished block, where the user may rename `Focus session`, attach tasks/goals, add notes, set life area, and refine the timestamps.

After saving those details, open the existing focus-check-in form in `focus_checkin` mode for that same completed focus slot. Ratings and note remain optional. Closing the details editor or check-in never loses the finished block and does not generate a reminder.
