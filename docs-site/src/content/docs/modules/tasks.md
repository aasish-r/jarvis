---
title: Tasks
description: Add, schedule, repeat and finish the things you've decided to do.
sidebar:
  order: 2
covers:
  - frontend/src/pages/Tasks.tsx
  - frontend/src/components/Task*.tsx
  - frontend/src/components/QuickAddModal.tsx
  - frontend/src/components/BulkActionBar.tsx
  - frontend/src/components/CommentThread.tsx
  - frontend/src/viewComponents/TaskBoardView.tsx
  - frontend/src/viewComponents/WhiteboardView.tsx
  - frontend/src/lib/taskPresentation.ts
  - backend/app/domains/tasks/**
  - backend/app/domains/comments/**
  - backend/app/ai/capabilities/tasks.py
  - backend/app/ai/capabilities/task_board.py
  - backend/app/ai/capabilities/task_writes.py
---

Tasks holds the things you've decided to do. Give them a day, mark them done, skip them, or make them repeat. You can see them by week or by status.

## Where to find it

Planner, then **Tasks**, at `/tasks`. The conversation stays on the left on desktop, or behind the conversation bar on mobile.

## What you can do

- **Add a task** with **+ Add**. The form includes a due date and an optional planned cost.
- **Switch views.** Two tabs, **Week** and **Board**, appear on wider screens. Week shows "Quotas this week" and then one section per day. Drag a task to another day to reschedule it. **Board** groups tasks by status: Pending review, Backlog, Scheduled, In progress, Done and Skipped.
- **Find tasks.** The search box ("Search, or tell me what to find…") accepts plain sentences and turns them into a filter. You can also filter by life area (All, Work, Personal), priority, due and scheduled dates, and goal.
- **Edit a task.** Open one to change its priority, estimate, due date, scheduled date and time, goal and repeat rule. It also has **Comments** and **History**. Deferring or skipping asks for an optional reason.
- **Act on many at once.** Tick several tasks. The bulk bar offers Complete, Reschedule, Defer, priority, life area and Delete.
- **Repeat.** A repeating task makes one ordinary task per scheduled day. A quota habit ("3 times a week, any day") counts completions instead. A day you leave alone past a two-day grace is marked **Missed**.

The zone board (Today, This week, Someday, Crossed off) is a different thing. It is the Whiteboard on [home](/modules/today/). The Board tab here is by status.

## Ask Jarvis

- "Add 'renew passport' for Friday."
- "Move everything from today to next Monday."
- "I worked out today."
- "Make the gym habit four times a week."
- "Mark the dentist task done."
- "Clear out the backlog."

Single changes apply straight away with an **Undo** button. Deleting a task, or many at once, shows a **Confirm** card with **Approve** and **Reject**. Deleting one day of a repeating task removes only that day. See [How Jarvis asks before acting](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Occurrence**: the task for one scheduled day of a repeating task.
- **Quota**: a repeat of N times a week or month, on any day.
- **Deferral**: moving a task to a later day. It doesn't count as finishing it.
- **Habit**: a repeating task linked to a [goal](/modules/goals/).
