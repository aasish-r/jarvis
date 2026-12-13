---
title: Capture now, review later
description: Write things down quickly, then approve, edit or dismiss what Jarvis pulls out.
sidebar:
  order: 3
covers:
  - frontend/src/pages/Journal.tsx
  - frontend/src/components/BellDropdown.tsx
  - frontend/src/components/BellCard.tsx
  - frontend/src/components/StatementUnlockItem.tsx
  - frontend/src/viewComponents/SuggestionReviewView.tsx
  - backend/app/domains/journal/**
  - backend/app/domains/suggestions/**
  - backend/app/ai/journal_reader.py
  - backend/app/ai/capabilities/journal.py
  - backend/app/ai/capabilities/suggestions.py
---

You do not have to organize anything while it is happening. Write or say it, and Jarvis picks out what you did and decided, and shows what it did in the journal margin, or queues suggestions from conversation in the bell.

## 1. Capture

There are two ways to get words in.

- **Write in the Journal.** Open [Journal](/modules/journal/) and type under "How was today?". Today's entry saves as you type ("Autosaving…", then "Saved").
- **Tell the assistant.** Say "Add to today's journal: good run this morning, need to call the bank, tired after lunch."

## 2. Let Jarvis read it

About a minute and a half after you stop writing, Jarvis reads the new lines of your entry. What you say is done or decided is applied for you: a run you did, a task you finished, a call you made. Each action shows as a note in the margin beside its line, with **Undo** and **Discuss**. If something is unclear, or the action would delete or overwrite something, the note says "needs your OK" and offers choices. Wishes and venting change nothing. On a past day, nothing applies by itself; every change waits for your OK. See [Journal](/modules/journal/).

Nothing from the journal lands in the bell or in the conversation.

## 3. Review the bell

The bell in the top bar shows how many items are waiting. Open it and pick an item. It opens as a review in the **Pane** on the right.

- **Approve** creates the real record, such as a task.
- **Dismiss** removes it without applying it.
- **Edit** it first, then approve.

Approving cannot be undone, so check the item first. You can also ask: "Show me what's waiting in my review queue."

## 4. Edit by talking

While an item is open for review, change it in conversation.

- "Make it repeat daily."
- "Set the priority to 2."
- "Schedule it tomorrow."
- "Rename it to 'Call the bank about the card'."
- "Move the due date to Friday."

Then say "Approve it" or "Dismiss it." Jarvis acts on the item you are looking at.

## Other things you might find in the bell

The bell also holds Money questions, check-backs for overdue tasks, renewal prompts and statement unlocks. A check-back opens a conversation when you tap it. Money questions open in a review. A statement unlock is answered right in the bell: when a locked statement needs a detail such as your date of birth, type it in the masked box. It never goes through the conversation, and only you can see it again, by tapping Show in Settings › What Jarvis knows. See [Today](/modules/today/). See [Track spending](/guides/track-spending/).

## Tips

- Writing more than once a day is fine. Jarvis reads only the lines that are new or changed.
- Reflections are written for you from your day. Ask "What was my reflection for yesterday?"
- The weekly review can pick up a focus pattern from the [Focus page](/modules/mental-health/) as its one pattern, and offers **Keep it as a lesson** when last week's change held. See [Journal](/modules/journal/).

See [Today](/modules/today/) for the bell and [everything the assistant can do](/assistant/capabilities/).
