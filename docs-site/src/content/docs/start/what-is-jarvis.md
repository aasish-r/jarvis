---
title: What Jarvis is
description: Jarvis is a personal life-management assistant you run through conversation.
sidebar:
  order: 1
covers:
  - backend/app/ai/assistant.py
  - backend/app/domains/conversation/**
  - frontend/src/components/AppShell.tsx
  - frontend/src/components/TopNav.tsx
  - frontend/src/components/AssistantConversation.tsx
---

Jarvis is built for one person running their own life: their days, tasks, money, health, goals and reflection. It is not a team tool. Everything in it belongs to your account.

## Talk first, click second

You talk to one assistant. It answers questions ("How much can I spend before payday?") and it acts ("Add a task to renew my passport on Friday"). It can do this across every module, so you do not need to learn where each feature lives.

The screens still matter. They are for looking at things and making quick adjustments by hand. On desktop, the conversation stays open on the left of every screen, with the page beside it. The **Jarvis** button in the top bar collapses it to a slim rail, and the "J" on the rail brings it back. On mobile, it sits behind a conversation bar, and you tap the bar to open it.

When you ask about something visual, the assistant opens a view in the side panel next to the conversation. That might be a task list, the day calendar or a money overview. You can keep talking while you look at it.

## It remembers what you tell it

Tell Jarvis a lasting fact, such as "the maid comes Tuesdays and Fridays", and it saves it and recalls it in later conversations. When it saves one, the line under its reply reads "Saved under <group>" with an Undo; tap it to see the memory beside the conversation. You can see, edit or forget everything it remembers in Settings › What Jarvis knows. Sensitive details it needs to open your locked statements, such as your date of birth or PAN, are kept encrypted and listed with their values hidden. Only you can see one, by tapping Show on its row, and none is ever sent to the AI model. Jarvis works out statement passwords itself and asks only for what it is missing. See [Memory](/modules/memory/).

## It is honest about limits

Jarvis cannot act on everything. A few areas have no assistant access on purpose; see [What it deliberately doesn't do](/assistant/capabilities/#what-it-deliberately-doesnt-do). When you ask for something it has no action for, it says so plainly instead of pretending. It also records the request, so you can see what you have asked for that it could not do. That list is called Limitations, and you open it from your name menu in the top bar.

Changes are not silent. Ordinary changes can be undone, and deletes ask first. See [How Jarvis asks before acting](/start/trust-and-privacy/).

## A tour of the modules

The top navigation is Reflect, Health, Planner and Money, with Settings under the gear. They group like this.

- **Today**: your home screen. The conversation plus your whiteboard of today's tasks. See [Today](/modules/today/).
- **Planner**
  - [Tasks](/modules/tasks/): things you have decided to do.
  - [Calendar](/modules/calendar/): your day on a time grid, with focus blocks.
  - [Goals](/modules/goals/): what you are working toward, the habits behind it, and each goal's history and progress notes.
  - [Notes](/modules/notes/): reference material and ideas, in lists.
- **Health**: one page for your workouts, meals, weight, sleep and health record. See [Health](/modules/whole-health/) and [Fitness](/modules/fitness/).
- **Reflect**
  - [Journal](/modules/journal/): daily writing that Jarvis reads and acts on, with notes in the margin and reflections beneath it.
  - [Focus](/modules/mental-health/): how your focus blocks went, what pulled you away, and one change to try next week.
  - [Learnings](/modules/learnings/): lessons worth keeping.
- **Money**: accounts, spending, bills and what is [available](/modules/money/).
- **Settings**: what Jarvis knows, your profile, coaching, notifications, connections and digital wellbeing, one section at a time. See [Settings](/modules/settings/).

[Guidelines](/modules/guidelines/) (rules the planner should respect) are not in the top bar.

## Next

Go to [Getting started](/start/getting-started/).
