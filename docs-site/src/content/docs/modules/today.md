---
title: Today and the conversation
description: The home screen, where you talk to Jarvis and see today's board, your review queue and coaching.
sidebar:
  order: 1
covers:
  - frontend/src/pages/Today.tsx
  - frontend/src/components/AppShell.tsx
  - frontend/src/hooks/useConversation.ts
  - frontend/src/components/AssistantConversation.tsx
  - frontend/src/viewComponents/ConfirmationCard.tsx
  - frontend/src/viewComponents/WhiteboardView.tsx
  - frontend/src/viewComponents/SuggestionReviewView.tsx
  - frontend/src/components/Bell*.tsx
  - frontend/src/components/StatementUnlockItem.tsx
  - frontend/src/components/CoachMargin.tsx
  - frontend/src/components/NotificationsPanel.tsx
  - backend/app/domains/conversation/**
  - backend/app/domains/coaching/**
  - backend/app/domains/suggestions/**
  - backend/app/domains/notifications/**
  - backend/app/ai/capabilities/coaching.py
  - backend/app/ai/capabilities/coaching_board.py
  - backend/app/ai/capabilities/coaching_methods.py
  - backend/app/ai/capabilities/suggestions.py
---

Home is where Jarvis lives. You talk to the assistant, and it answers questions and makes changes across every other module. When nothing else is open, the rest of the screen shows today's board.

## Where to find it

Home is the `/` address. You land here when you open Jarvis. On desktop the conversation sits on the left of every screen, open by default on module pages too, with the page beside it. On mobile it sits behind a compact conversation bar that shows "Jarvis" and a message count. Tap it to open the conversation in a drawer.

On desktop the top bar's **Jarvis** button collapses the conversation to a slim rail. The "J" on the rail expands it again, and a dot there tells you there is a new message. Each page you visit remembers its own state. The Settings sections count as one page, so moving between them keeps the conversation as you left it. Below the desktop width, a module page opens with the conversation collapsed.

## What you can do

### Talk to Jarvis

Type in the "Message Jarvis" box. A new thread says "Ask me anything." Jarvis can look things up, make changes and open screens for you. On the Health page the box reads "Tell Jarvis what you ate, how you slept, or drop in a report…", with up to three prompt chips above it. A chip fills the box without sending it. A reply may end with one Health tip, for example after your third weigh-in.

### See what Jarvis opens

The area beside the conversation is the side panel. When Jarvis shows you something (a task list, your day, a goal, a suggestion to review), it opens there. When nothing is open, the panel shows the Whiteboard. On other pages, the page you are on fills that space.

### Work the Whiteboard

The Whiteboard is today's board. Its header shows how many tasks are open and how many you have crossed off. Cards sit in zones:

- **Today** and **Crossed off** are always visible.
- **This week** and **Someday** sit in a second row. Use the **Show** and **Hide** control to open or fold it.

Tick a card to cross it off. A crossed-off card can be restored. You can move cards in your day earlier or later. **Put today on the calendar** sends today's cards to the [calendar](/modules/calendar/), which suggests times. See [Tasks](/modules/tasks/) for more on tasks.

### Review what Jarvis picked up

Jarvis can pull suggestions out of what you tell it, such as a possible task. These wait in the bell, titled "Notifications" (with "No notifications" when empty). Tap an item to open it in the side panel. There you can **Approve** it, edit it first, or **Dismiss** it. Nothing is created until you approve. Overdue tasks also show up in the bell the day after they were due, so you can talk them through.

### Coaching

Beside the board, a coach margin may show one observation, a few suggested moves under **Add to today**, **Add to this week** and **Worth a look**, and a learning card. Accepting a suggestion never creates a task by itself. Jarvis can also review your day, compare planned time with calendar time, and run a weekly review. Once your focus blocks have some history, a pattern in how they go (a time of day, an app that keeps breaking them, or a reason you gave at the pause) can be raised here too. These need the "Calendar and timetable" switch in Settings; with it off, no focus pattern appears. See [Mental health and focus](/modules/mental-health/). Your daily summary and reflections are on the Journal page, not here.

### Undo and confirm

A logging receipt names the day it went to, such as "for today, Wed Dec 2" or "for yesterday, …". A logged condition episode names the condition.

Ordinary changes apply straight away, and an **Undo** button appears under Jarvis's message. When the change is a saved memory, the line reads "Saved under <group>" with **Undo** beside it, and tapping it opens [What Jarvis knows](/modules/memory/) beside the conversation. Deletes and other hard-to-reverse changes show a **Confirm** card with **Approve** and **Reject**. Nothing happens until you approve. An unanswered request expires after an hour. See [How Jarvis asks before acting](/start/trust-and-privacy/).

### Name a card

When a credit card's mail never names it, the bell asks once, "What do you call HDFC Bank Credit Card ••6148?". Type the name in the box right there; it is not an item you open in the conversation. The item clears itself once the card has a name, and a dismissed one stays dismissed. See [Money](/modules/money/).

### Unlock a statement

When a bank, card, loan or fund statement arrives locked, Jarvis tries to open it itself, building the password from your [private facts](/modules/memory/) and the formats banks commonly use. For a bank it doesn't know, it looks the format up on the web. If it is missing one detail, the bell shows a single item asking for just that, such as "Your date of birth". One item covers every statement waiting on that detail. Type the answer in the masked box right there; it is not an item you open in the conversation. When it works, the statement opens and the item clears itself. If the answer was saved but the statement still didn't open, the item stays, so you can try again.

Only as a last resort does the bell ask for the statement's password itself, one item per card, loan or fund scope, listing the formats Jarvis tried. Each "Jarvis tried" line has **Show**, which shows the exact password Jarvis built from your details, or says which detail it no longer has. If your password matches a format Jarvis could have built, it learns it, so the next one needs no question. If it was a typo in a saved detail, Jarvis fixes the detail and offers **Undo**. Dismiss an item and it stays dismissed.

## Ask Jarvis

- "What's on my board today?"
- "How did yesterday go?"
- "Let's do my weekly review."
- "Show me what's waiting in my review queue."
- "Approve it, and make it repeat every Monday."
- "What did I write in my reflection last night?"
- "My PAN is ..." (saved privately and hidden; see [What Jarvis knows](/modules/memory/)).

Jarvis can read your stored reflections but never writes them. Approving a suggestion has no undo: once approved, it becomes an ordinary task (or other record) that you edit or delete in its own module.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Side panel**: the area beside the conversation where Jarvis opens views.
- **Whiteboard**: today's board, grouped into zones.
- **Zone**: one of Today, This week, Someday or Crossed off.
- **Check-back**: an overdue task that appears in the bell the day after it was due. It never sends a push.
- **Statement unlock**: a bell item asking for one missing private detail, or last of all a statement's password, answered in a masked box.
- **Card name**: a bell item asking what you call a credit card, answered in place.
- **Coach margin**: the read-only coaching notes beside the board.
