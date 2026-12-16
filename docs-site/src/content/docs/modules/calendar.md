---
title: Calendar and focus
description: Plan your day on a time grid, run focus sessions and connect Google Calendar.
sidebar:
  order: 3
covers:
  - frontend/src/pages/Planner.tsx
  - frontend/src/components/Planner*.tsx
  - frontend/src/components/TimeGrid.tsx
  - frontend/src/components/GridBlock.tsx
  - frontend/src/components/ManualSlotPopover.tsx
  - frontend/src/components/CancelBlockPopover.tsx
  - frontend/src/components/SessionFeedbackForm.tsx
  - frontend/src/components/SuggestedPlanLayer.tsx
  - backend/app/domains/planner/**
  - backend/app/domains/timetable/**
  - backend/app/domains/gcal/**
  - backend/app/ai/capabilities/planner.py
---

The Calendar is your day plan. It shows focus blocks and meetings on a time grid, with a header for switching view and starting focus. It can also show Google Calendar events and suggest times for today's tasks.

## Where to find it

Planner, then **Calendar**, at `/planner`. On desktop the conversation opens on the left with the page beside it; the chevron in its header folds it into a slim strip, and Ctrl+. toggles it. On mobile, open the conversation from the menu in the top bar.

## What you can do

- **Read the day** in the daily time grid, in 30-minute rows.
- **Create a slot** with **New slot**. Choose a type, a life area and whether it repeats ("Does not repeat" or a rule). Open a slot to edit it. Drag and resize blocks to change their time.
- **Run a focus session.** **Start focus** begins an open-ended session. While it runs, the top bar shows "Focusing mm:ss" with a **Finish** button, and that button ends it. About ten minutes after a planned focus block ends, you get one prompt to check in. Tapping it highlights the block so you can tick it or cancel it. While a focus block is running, opening a tracked app on your phone or a tracked site in Chrome asks what pulled you there; starting, finishing or changing the block tells your paired phone straight away, silently, so the pause starts and stops at once. Planned focus blocks count toward the planned minutes on the Focus page. Meetings never pause. See [Mental health and focus](/modules/mental-health/).
- **Resolve a block.** Mark it done, mark a missed past block as done, or **Cancel block**. Cancelling a repeating block lets you pick "This slot", "This and following" or "All slots", with an optional reason.
- **Switch the view.** The header's **All / Work / Personal** switch filters the day by life area.
- **Bring tasks onto the calendar.** Ask Jarvis, or use **Put today on the calendar** (below). Suggested tasks that don't fit say they're "still on your board".
- **Get suggested times.** Use **Put today on the calendar** from your board in the Pane (ask "What's on my board today?"). See [home](/modules/today/). Suggested blocks appear as ghosts. Nothing is booked until you accept them, one by one or with **Approve All**.
- **Connect Google Calendar.** If it isn't connected, a setup card offers **Connect Google Calendar**, which takes you to **Settings › Connections**. Connected events appear as "Calendar event" blocks.

Jarvis also keeps a weekly timetable (sleep, work, focus windows) that it uses behind the scenes. There is no screen for it yet, so you can't view or edit it here.

## Ask Jarvis

- "What does my day look like?"
- "Block 2 to 4 for deep work on the grant."
- "Move that meeting to 3pm."
- "I just finished a 30 minute focus session on this."
- "Start a work focus session."
- "Start a focus session, I'm working on the report."
- "I finished that block."
- "Skip my 3pm block, I'm too tired." (drops it, with your reason)
- "Delete that focus session, it was a mistake." (removes it everywhere)

Changes apply straight away with an **Undo** button. Deleting a slot shows a **Confirm** card first; deleting one slot can still be undone afterwards, deleting the rest of a repeat cannot. Jarvis only logs a focus session when you give it the length. See [How Jarvis asks before acting](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Slot**: a planned block of time, either focus or a meeting.
- **Focus session**: a focus block you worked through, live or logged afterward.
- **Check-in**: the single prompt after a focus block ends.
- **Dropped**: a block that ended without being done. Cancelling counts as dropping it.
- **Deleted**: a slot that should never have existed, such as a focus session logged by mistake. It disappears from the day, the Focus page, momentum and the coach, and is not counted as dropped.
