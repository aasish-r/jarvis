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

The screens still matter. They are for looking at things and making quick adjustments by hand. On desktop, the conversation stays open on the left of every screen, with the page beside it. The chevron in its header folds it into a slim strip, and the chevron on the strip opens it again. **Ctrl+.** does the same from any page, and Jarvis remembers whether you left it open or closed. On a phone, the Home screen has a conversation bar that opens the conversation. On other screens, open it from the menu in the top bar.

When you ask about something visual, the assistant opens a view in the **Pane** on the right, never inside the conversation. That might be a task list, the day calendar or a money overview. A reply that came with a view also carries a small chip, and tapping it opens the view again. You can keep talking while you look at it. The exception is a request that needs your approval: its **Confirm** card with **Approve** and **Reject** appears inline in the conversation, on every page, and a dot marks the folded strip while one waits.

When you tell Jarvis about focus time, it goes by tense. "I'm starting a focus session" starts one now. "I just finished 30 minutes of focus" logs a session that is already over. "Focus tomorrow at 9" plans one for later.

## It remembers what you tell it

Tell Jarvis a lasting fact, such as "the maid comes Tuesdays and Fridays", and it saves it and recalls it in later conversations. When it saves one, the line under its reply reads "Saved under <group>" with an Undo; tap it to open that memory in the Pane. You can see, edit or forget everything it remembers in Settings › What Jarvis knows. Sensitive details it needs to open your locked statements, such as your date of birth or PAN, are kept encrypted and listed with their values hidden. Only you can see one, by tapping Show on its row, and none is ever sent to the AI model. Jarvis works out statement passwords itself and asks only for what it is missing. See [Memory](/modules/memory/).

## It is honest about limits

Jarvis cannot act on everything. A few areas have no assistant access on purpose; see [What it deliberately doesn't do](/assistant/capabilities/#what-it-deliberately-doesnt-do). When you ask for something it has no action for, it says so plainly instead of pretending. It also records the request, so what you asked for and it could not do is kept for review.

Changes are not silent. Ordinary changes can be undone, and deletes ask first. See [How Jarvis asks before acting](/start/trust-and-privacy/).

## A tour of the modules

The top bar starts with a house icon for **Home**, then Reflect, Health, Planner and Money. Your name opens a menu with **Settings** and **Log out**. The modules group like this.

- **Home**: the house icon. Screen 1 is Today, one list of today's tasks. Pages you add to Home from the Pane sit on later screens. See [Today](/modules/today/).
- **Planner**
  - [Tasks](/modules/tasks/): things you have decided to do.
  - [Calendar](/modules/calendar/): your day on a time grid, with focus blocks.
  - [Goals](/modules/goals/): what you are working toward, the habits behind it, and each goal's history and progress notes.
  - [Notes](/modules/notes/): reference material and ideas, in lists.
- **Health**: one page for your workouts, meals, weight, sleep and health record. See [Health](/modules/whole-health/) and [Fitness](/modules/fitness/).
- **Reflect**
  - [Journal](/modules/journal/): daily writing that Jarvis reads and acts on, with notes in the margin and reflections beneath it.
  - [Focus](/modules/mental-health/): how your focus blocks went, what pulled you away, and one change to try next week.
- **Money**: accounts, spending, bills and what is [available](/modules/money/).
- **Settings**: from your name menu. What Jarvis knows, your profile, coaching, notifications, connections and digital wellbeing, one section at a time. See [Settings](/modules/settings/).

Lessons and rules you tell Jarvis are kept in What Jarvis knows, not on a page of their own. See [Rules](/modules/guidelines/).

## Next

Go to [Getting started](/start/getting-started/).
