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
  - frontend/src/components/GoalWorkspaceList.tsx
  - frontend/src/components/GoalWorkspaceHeader.tsx
  - frontend/src/components/GoalHistory.tsx
  - frontend/src/components/GoalProgressNotes.tsx
  - frontend/src/hooks/useGoalHistory.ts
  - backend/app/domains/goals/**
  - backend/app/ai/capabilities/goals.py
---

Goals is where you write down what you're working toward. You can nest sub-goals under a parent goal. You can also attach habits, which are repeating tasks that count toward a goal. Each goal also shows its history and its progress notes, so there is one place to see how it is going.

## Where to find it

Planner, then **Goals**, at `/goals`. The conversation stays on the left on desktop, or behind the conversation bar on mobile.

## What you can do

On a wide window the goal list is on the left and the selected goal is on the right. On a narrow window the list sits above the goal. `/goals?goal=<id>` opens a specific goal.

- **Pick a goal** from the list. Sub-goals are indented under their parent. Each row shows the life area and one line: this week's habit completions, or the target. Inactive goals are dimmed and say so.
- **Read the header.** It shows the goal's name, why, life area, status, target and deadline. For a sub-goal, a link at the top returns to its parent.
- **Create a goal** with **+ New goal** under the list. The form asks "What are you working toward?" and "Why does this matter?". You can also set a life area (Personal or Work) and a parent goal (or none).
- **Edit a goal** with **Edit** in the header. You can change the description, the reason, the life area and the parent goal.
- **Deactivate or activate** a goal with the status button in the header.
- **Delete a goal** with **Delete**. Its habits keep running as ordinary tasks. You're asked to confirm first.
- **Add habits.** The **Habits** section has **+ Add a habit**. Edit a habit's repeat rule from its edit control. Stopping a habit keeps the days you already logged and ends future ones.
- **Look back in History.** A month calendar, Monday first, fills each past day where you did something for the goal. Move between months, and pick a day to see its **Done** list: the habits you ticked and the tasks you finished.
- **Read the Progress notes.** Every progress note for the goal, newest first, each with its date and text. Progress notes come from your journal: when you write about a goal there, Jarvis saves a note against it. Until then the section says "No progress notes yet."
- **See a parent roll up its sub-goals.** A parent's habits, History and Progress notes include its sub-goals'. Habits from a sub-goal appear under its name, and a Done item from one says which sub-goal it belongs to.
- **Measure a goal from your data.** A goal can be measured by weight, sleep, steps, workouts or kcal. Its current value then comes from what you log, so you never type progress for it. Asking Jarvis to update its progress by hand is refused with "log the data instead". The [Health page](/modules/whole-health/) shows it on the matching card, with the target, progress, pace and habits.
- **Filter tasks by goal** on the [Tasks](/modules/tasks/) page.

When you ask the assistant to show your goals, the list opens in the side panel. Tapping a goal's name there opens it on this page. How a week went is a question for Jarvis; see [Progress](/modules/progress/).

## Ask Jarvis

- "Add a goal to run a half marathon by June."
- "Show me my goals and this week's habits."
- "Mark the thesis goal as completed."
- "Make the reading habit three times a week."
- "Delete the old travel goal."
- "How was my week on the thesis goal?"

Jarvis can mark a goal as completed. The Goals page itself only toggles between active and inactive. Deleting a goal shows a **Confirm** card that says how many habits will keep repeating as ordinary tasks, and it can be undone with **Undo**, which brings back its habits and progress notes. Other changes apply straight away with an **Undo** button. See [How Jarvis asks before acting](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Habit**: a repeating task linked to a goal. How much you planned, did and have left this week is worked out from your tasks.
- **Quota**: "N times a week or month", with no set day.
- **Progress note**: a line about a goal, with a date, that Jarvis saves from your journal.
- **Missed**: a past habit day the system closed after a two-day grace.
