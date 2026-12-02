---
title: Progress
description: A goal's history now lives on the Goals page; Jarvis answers how a week went.
sidebar:
  order: 6
covers:
  - backend/app/domains/progress/**
  - backend/app/ai/capabilities/progress.py
---

Progress is no longer a page of its own. A goal's history and progress notes are on the [Goals](/modules/goals/) page, under each goal. `/progress` takes you there.

## Where to find it

Planner, then **Goals**, at `/goals`. Pick a goal and read **History** and **Progress notes**.

## Ask Jarvis

- "How was my week on the thesis goal?"
- "Which days this week had something done?"
- "Did I keep up my habits this week?"

Jarvis can only read here. It looks at one week at a time, by default the current week starting Monday. For a goal, it tells you the days with something done, how many habit completions you made out of those planned, what was done, and that week's progress notes. Nothing here changes anything, so there is nothing to undo or confirm.

See [everything the assistant can do](/assistant/capabilities/).
