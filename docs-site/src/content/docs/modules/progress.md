---
title: Progress
description: A monthly calendar showing how each goal is going, day by day.
sidebar:
  order: 6
covers:
  - frontend/src/pages/Progress.tsx
  - frontend/src/components/ProgressCalendar.tsx
  - frontend/src/lib/progressCalendar.ts
  - backend/app/domains/progress/**
  - backend/app/ai/capabilities/progress.py
---

Progress is a monthly calendar of how a goal is going. It shows the evidence you logged, how well you kept your plan, your focus work and recovery. It only reads what you've already done elsewhere in Jarvis.

## Where to find it

Planner, then **Progress**, at `/progress`. The conversation stays on the left on desktop, or behind the conversation bar on mobile.

## What you can do

- **Pick a goal.** Choose a parent goal from the selector. If it has sub-goals, a second selector lets you choose one, or "All Children". Only active [goals](/modules/goals/) appear.
- **Move between months.**
- **Read the calendar.** Each day carries quality marks. A day with nothing shows "No activity".
- **Open a day** for its detail:
  - **Habits**: the goal's repeating tasks and how each went that day. Hidden if there are none.
  - **Wins**
  - **Focus session**, with "Focused work completed"
  - **Challenge:** what got in the way
  - **Evidence logged**: days with goal progress or learning evidence.

## Ask Jarvis

- "How was my week on the thesis goal?"
- "Which days this week had real progress?"
- "Did I keep up my habits this week?"

Jarvis can only read here. It looks at one week at a time, by default the current week starting Monday. Nothing on this page changes anything, so there is nothing to undo or confirm.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Habit**: a repeating task linked to a goal.
- **Done and dropped**: how a day's item ended.
- **Missed**: a repeating day the system closed after a two-day grace.
