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
  - backend/app/ai/capabilities/journal.py
  - backend/app/ai/capabilities/suggestions.py
---

You do not have to organize anything while it is happening. Write or say it, and Jarvis picks out the tasks and other items for you to review later.

## 1. Capture

There are two ways to get words in.

- **Write in the Journal.** Open [Journal](/modules/journal/) and type under "How was today?". Today's entry saves as you type ("Autosaving…", then "Saved").
- **Tell the assistant.** Say "Add to today's journal: good run this morning, need to call the bank, tired after lunch."

## 2. Let Jarvis extract

A little after you stop writing, Jarvis reads the entry and pulls out actionable items, such as a task or a workout. If you do not want to wait, use **Extract insights** on today's entry. On past days the button reads **Extract now** or **Retry extraction**.

Confident items are added for you. Less certain ones wait in the bell. Afterward you see a receipt such as "Jarvis added 2 items · 1 suggestions waiting · **Undo**". Undo removes what that run created, but keeps anything you have since completed or edited.

## 3. Review the bell

The bell in the top bar shows how many items are waiting. Open it and pick an item. It opens beside the conversation as a review.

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

The bell also holds Money questions, check-backs for overdue tasks, renewal prompts and statement unlocks. A check-back opens a conversation when you tap it. Money questions open in a review. A statement unlock is answered right in the bell: when a locked statement needs a detail such as your date of birth, type it in the masked box. It never goes through the conversation, and only you can see it again, by tapping Show in Settings › Memory. See [Today](/modules/today/). See [Track spending](/guides/track-spending/).

## Tips

- Writing more than once a day is fine. Jarvis does not duplicate items it has already pulled out.
- Reflections are written for you from your day. Ask "What was my reflection for yesterday?"

See [Today](/modules/today/) for the bell and [everything the assistant can do](/assistant/capabilities/).
