# Progress Transformation Calendar

**Date:** 2026-07-02
**Status:** Draft for review

## Goal

Redesign `/progress` around a motivating transformation calendar for one active parent goal, for example:

> Become unrecognisable in 6 months

The page should show how far the user has come across multiple fronts without shaming gaps. It should answer:

- Which sub-goals moved today?
- Was today meaningful, focused, planned, or recovered from friction?
- What wins accumulated this week?
- How did the user keep moving when days were messy?

## Approved Direction

Use one large calendar, not separate rows per goal.

Each day tile is mostly neutral and explainable:

- Icons show which sub-goals had progress.
- A small day-type badge summarizes the character of the day.
- A compact quality meter shows why the day mattered.
- Future dates stay empty.
- Missing data stays empty.

Do not use projected data. Jarvis should not invent optimism.

## Non-Goals

- No prediction or future fill.
- No separate analytics dashboard.
- No custom charting dependency.
- No gamified punishment, failed-streak language, or berating copy.
- No icon picker in V1 unless the existing goal data cannot produce usable icons.

## Page Layout

### Header

Show the current transformation goal selector:

```text
Progress
Transformation goal - Become unrecognisable in 6 months
```

V1 can default to the first active parent goal with active child goals. If there are multiple parent goals, use a simple native select or existing pill/dropdown pattern.

### Hero Summary

Show a short transformation summary:

- Day count within the goal window, if the goal has a deadline.
- Days with real proof.
- Multi-front days.
- Recovery days after friction.
- Protected focus tied to the goal, when mental/focus data is available.

Tone:

```text
Show proof, not a vague productivity heatmap.
```

The supporting copy should reinforce that empty days are information, not failure.

### Calendar

Render a large month calendar with big blocks. V1 can render the current month plus navigation. A six-month wall can come later if the single month works well.

Each tile contains:

- Date number.
- Sub-goal icons, one per active child goal that had progress that day.
- Optional day-type badge.
- Four tiny quality bars.
- Optional short caption for the strongest evidence.

Future dates render blank. Days before the goal start date render muted or blank. The goal start date is derived from the parent goal's `created_at` date unless a later explicit progress start date is added.

### Summary Below

Below the calendar, show two compact sections:

- **Wins this week:** concrete progress pulled from goal progress notes, completed tasks, fitness, planner, and mental focus signals.
- **How we kept moving:** recovery-oriented explanation of challenges and corrections.

This copy should be supportive:

```text
The comeback is the win.
```

Avoid:

```text
You failed to keep your streak.
```

## Day Tile Model

### Sub-goal Icons

Icons represent child-goal fronts, not colors.

Initial icon mapping can be deterministic:

| Front | Icon |
| --- | --- |
| body, weight, fitness, health | dumbbell |
| career, promotion, work | briefcase |
| music, guitar, piano, singing | music note |
| focus, mental, deep work | target |
| learning, study, course | book |
| money, finance | wallet |
| default | flag |

Use existing icon library conventions from the frontend when implemented. If `lucide-react` is already available, use it. Do not add a new icon package for this.

### Day Type

A day can receive one badge:

| Badge | Meaning |
| --- | --- |
| `build` | Multiple fronts moved, or one front had significant evidence. |
| `deep` | Focus depth was high and distraction leakage was low. |
| `recover` | The day followed friction, missed planning, or distraction, but the user returned. |
| `maintain` | Small progress happened and the system stayed alive. |

No badge is better than a misleading badge.

### Quality Bars

Use four tiny bars instead of a darker heatmap as the primary productivity signal.

Each bar is binary for V1:

1. **Goal evidence:** at least one child goal had real progress.
2. **Plan integrity:** planner slots were followed by linked completed tasks or clean focus evidence.
3. **Focus depth:** focus blocks or deep work happened with low distraction leakage.
4. **Recovery:** the day corrected a recent slip, resumed after a gap, or preserved a small action during a hard day.

This is better than pure color intensity because it distinguishes meaningful progress from busyness.

## Scoring Rules

Keep the V1 scoring boring and inspectable.

### Real Proof

A child goal counts as moved on a date if any of these exist:

- Confirmed `goal_progress` entry for that goal on that date.
- Confirmed completed task tied to that goal on that date.
- Planner slot tied to a completed task for that goal on that date.
- Domain-specific signal mapped to that goal, such as fitness weight/workout data for a body goal or mental focus data for a focus goal.

Do not count future plans as progress.

### Significant Evidence

A front can be marked significant if:

- the progress note has high sentiment,
- a task completed with high priority,
- a measurable target moved,
- or it is the strongest evidence for that week.

V1 can avoid explicit significance if it adds too much code. The day-type badge still works without it.

### Recovery

Recovery should be positive, not punitive.

A recovery day is a day with real proof after:

- at least one empty day,
- a low plan-integrity day,
- or a high-distraction day.

If the data is not available, skip the recovery bar rather than guessing.

## Data Sources

Reuse existing Jarvis data:

- `goals` and `parent_goal_id` for the transformation goal and sub-goals.
- `goal_progress` for explicit progress notes.
- tasks tied to `goal_id` for completed work.
- planner slots tied to tasks/goals for plan integrity. Existing slots have `planned`/`cancelled` status, so V1 derives integrity from linked completed tasks, planned focus blocks, and low-distraction evidence rather than inventing a slot-completed state.
- fitness logs and body metrics for body goals where available.
- mental focus dashboard/wellbeing data for focus goals where available.

V1 should prefer a single backend read model over stitching many endpoints in the frontend.

## API Shape

Add one read endpoint for the Progress page:

```text
GET /api/progress/transformation-calendar?goal_id=<id>&start=YYYY-MM-DD&end=YYYY-MM-DD
```

Response:

```json
{
  "goal": {
    "id": "goal-id",
    "name": "Become unrecognisable in 6 months",
    "start_date": "2026-07-01",
    "deadline": "2026-12-31"
  },
  "fronts": [
    {
      "id": "body-goal-id",
      "name": "Weight reduction",
      "icon": "dumbbell"
    }
  ],
  "summary": {
    "days_with_proof": 19,
    "multi_front_days": 7,
    "recovery_days": 4,
    "protected_focus_minutes": 1860
  },
  "days": [
    {
      "date": "2026-07-02",
      "front_ids": ["body-goal-id", "career-goal-id", "focus-goal-id"],
      "day_type": "build",
      "quality": {
        "goal_evidence": true,
        "plan_integrity": true,
        "focus_depth": true,
        "recovery": false
      },
      "caption": "three fronts moved",
      "wins": [
        "Career evidence became visible",
        "Protected focus block completed"
      ],
      "challenge": null
    }
  ],
  "weekly_wins": [
    {
      "front_id": "career-goal-id",
      "title": "Career evidence became visible",
      "body": "Promotion work stopped being hidden inside random tasks."
    }
  ],
  "recovery_notes": [
    {
      "date": "2026-07-04",
      "body": "A messy day still had one small body proof and the next day recovered."
    }
  ]
}
```

If there is no selected parent goal, return an empty state payload rather than an error.

## Empty States

No active transformation goal:

```text
Create one parent goal for the next version of you, then add the fronts underneath it.
```

No data yet:

```text
No proof yet. Start with one small logged action today.
```

Future dates:

Render blank.

## Frontend Behavior

- Keep the existing warm Jarvis Progress styling: narrow content, serif headings, subtle borders, restrained gold accent.
- Use icon buttons/marks rather than color-coded fronts.
- Use the quality bars as the main day-strength signal.
- Day tile click opens a compact popover with evidence, wins, and challenge context.
- Calendar month navigation should not show generated data for future dates.

## Testing

Backend:

- Calendar endpoint returns empty future dates.
- Child-goal progress produces the right front icons.
- Completed goal-linked tasks count as proof.
- Recovery does not appear when there is no preceding friction signal.
- Empty parent-goal state is stable.

Frontend:

- Calendar renders large day tiles.
- Future dates are blank.
- Icons render for moved fronts.
- Quality bars render from booleans.
- Empty state appears when no transformation goal exists.

## Open Product Decision

V1 can start with one month at a time. A six-month wall should be added only after the month view is readable with real data.
