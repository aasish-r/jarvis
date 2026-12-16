---
title: Plan your day
description: See your day, shape it with tasks and calendar blocks, and review how it went.
sidebar:
  order: 1
covers:
  - frontend/src/components/AppShell.tsx
  - frontend/src/viewComponents/WhiteboardView.tsx
  - frontend/src/pages/Planner.tsx
  - frontend/src/pages/Tasks.tsx
  - frontend/src/components/PlannerHeader.tsx
  - backend/app/ai/capabilities/tasks.py
  - backend/app/ai/capabilities/planner.py
  - backend/app/ai/capabilities/coaching.py
  - backend/app/domains/planner/**
---

This guide takes you from "what is on today?" to "how did it go?" You can do every step by talking to Jarvis.

## 1. See today

Open Home. Screen 1 is **Today**: one list of today's tasks. Press a task's circle to cross it off in place. Each row's **⋯** menu has Open details, Skip, Move earlier, Move later and Delete. Delete has an **Undo** and no confirmation. To see your whole board, ask:

- "What's on my board today?"
- "What does my day look like?"

The board opens in the Pane with its four zones: TODAY, THIS WEEK, SOMEDAY and CROSSED OFF. The second prompt opens the day's time grid in the Pane. See [Today](/modules/today/).

## 2. Move and add tasks

Adjust the list with plain requests.

- "Add 'send the invoice' for today."
- "Move everything from today to next Monday."
- "Defer the dentist task to Friday."
- "Mark the report task done."

Each change shows an **Undo** button. Bulk moves apply to every matching task, so check the wording. Deleting a batch always asks you to confirm first. The Tasks page has no search box and no bulk selection, so tell Jarvis what to change instead. More in [Tasks](/modules/tasks/).

## 3. Put blocks on the calendar

Give your tasks time.

- "Block 2 to 4 for deep work on the grant."
- "Move that meeting to 3pm."

On your board in the Pane, **Put today on the calendar** hands today's cards to the [Calendar](/modules/calendar/). It shows suggested times as ghost blocks, and nothing is booked until you accept them. Choose **Approve All** to take the lot, or drag blocks to change them. If you connected Google Calendar, your events show as busy time.

## 4. Do the work, with a focus session

When you sit down to work, say:

- "Start a focus session, I'm working on the report."
- "Start a work focus session." (Jarvis tags it work.)
- "I started at 11:45 and I'm still going." (The session runs from 11:45.)

You can also use **Start focus** on the Calendar. While a session runs, the top bar shows "Focusing" with the elapsed time and a **Finish** button. When you finish, say "I'm done focusing", or press **Finish** in the top bar. Jarvis opens a short check-in. If you forgot to start one, say what you did in the past tense: "I just finished 30 minutes on this" or "I worked on the report from 10:15 for 45 minutes." A length on its own means the session ended now, so Jarvis records it as done straight away instead of starting a new one. If a session you forgot to stop covers most of that time, it becomes the one you described; a session you only just started keeps running. Otherwise a planned focus block at mostly the same time is ticked off as that session instead of getting a duplicate. Jarvis records exactly what you say and never invents a session. While a focus block is running, your phone and Chrome can ask "What pulled you here?" when a tracked app or site opens; starting or ending a session tells the phone straight away. See [Mental health and focus](/modules/mental-health/). Planned focus blocks also count toward the planned minutes on the Focus page.

Mark a block done by saying "I finished that block," or tick it on the grid. To drop one, use **Cancel block** and give a reason if you like.

## 5. Review the day

At the end of the day, ask:

- "How did today go?"
- "How did my plan compare to what actually happened?"

Jarvis reads the day's blocks and tasks with their outcomes (done or dropped, and why). It also compares planned time with the time your calendar shows as busy. It states those numbers as plain arithmetic, not as judgments about how focused you were.

On Sundays, try "Let's do my weekly review." It walks through four steps: the counts, one pattern, one change and next week's behavior.

## Tips

- Say "that meeting" or "that block". Jarvis looks at your day to work out which one you mean.
- Missed recurring tasks are closed quietly as **Missed** after a short grace period. They are not counted as your own skips.
- Not sure what Jarvis can do? See [everything the assistant can do](/assistant/capabilities/).
