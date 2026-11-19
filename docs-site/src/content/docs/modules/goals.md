---
title: Goals
description: Write down what you're working toward and keep the habits that count toward it.
sidebar:
  order: 4
covers:
  - frontend/src/pages/Goals.tsx
  - frontend/src/components/GoalCard.tsx
  - frontend/src/components/CreateGoalForm.tsx
  - frontend/src/components/GoalFilterBar.tsx
  - frontend/src/components/RepeatEditor.tsx
  - frontend/src/viewComponents/GoalListView.tsx
  - frontend/src/hooks/useGoals.ts
  - frontend/src/components/GoalDetailModal.tsx
  - frontend/src/hooks/useGoalProgress.ts
  - backend/app/domains/goals/**
  - backend/app/ai/capabilities/goals.py
---

Goals is where you write down what you're working toward. You can nest sub-goals under a parent goal. You can also attach habits, which are repeating tasks that count toward a goal.

## Where to find it

Planner, then **Goals**, at `/goals`. The conversation stays on the left on desktop, or behind the conversation bar on mobile.

## What you can do

- **See a goal's story.** Tap a goal's name to open it. You see its description, why, status, life area, target progress and target date. Below that is every progress note your journal recorded, newest first, each with its date and mood. It's read-only; edit with **Edit** on the card. If there are no notes yet, write about the goal in your journal.
- **Create a goal** with **+ New goal**. The form asks "What are you working toward?" and "Why does this matter?". You can also set a life area (None, Work, Personal) and a parent goal.
- **Edit a goal** with **Edit** on its card. You can change the description, the reason, the life area and the parent goal.
- **Activate or deactivate** a goal with the status button on its card. Only active goals appear in [Progress](/modules/progress/).
- **Delete a goal.** Its habits keep running as ordinary tasks. You're asked to confirm first.
- **Add habits.** Each goal has a "Habits" section with **+ Add habit**. Edit a habit's repeat rule from its edit control. Stopping a habit keeps the days you already logged and ends future ones.
- **Filter tasks by goal** on the [Tasks](/modules/tasks/) page.

Each card also shows a target date and progress text.

## Ask Jarvis

- "Add a goal to run a half marathon by June."
- "Show me my goals and this week's habits."
- "Mark the thesis goal as completed."
- "Make the reading habit three times a week."
- "Delete the old travel goal."

Jarvis can mark a goal as completed. The Goals page itself only toggles between active and inactive. Deleting a goal shows a **Confirm** card that says how many habits will be detached, and it can't be undone. Other changes apply straight away with an **Undo** button. See [How Jarvis asks before acting](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Habit**: a repeating task linked to a goal. How much you planned, did and have left this week is worked out from your tasks.
- **Quota**: "N times a week or month", with no set day.
- **Progress note**: a line about a goal, with a date and a mood from 1 to 5, that Jarvis saves from your journal.
- **Missed**: a past habit day the system closed after a two-day grace.
