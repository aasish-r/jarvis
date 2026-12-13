---
title: What Jarvis knows
description: The durable facts Jarvis remembers about you, and how to review, correct or forget them.
sidebar:
  order: 14
covers:
  - frontend/src/components/StatementUnlockItem.tsx
  - backend/app/domains/finance/capture/unlock.py
  - backend/app/domains/memory/**
  - backend/app/ai/capabilities/memory.py
  - frontend/src/components/MemoryPanel.tsx
  - frontend/src/viewComponents/MemoryListView.tsx
  - frontend/src/hooks/useMemories.ts
  - frontend/src/pages/Settings.tsx
---

Jarvis remembers lasting facts you tell it, in your own words: a person, a recurring schedule, a preference. It recalls them in later conversations so you don't repeat yourself. You can read, correct and forget every one.

## Where to find it

In **Settings**, in the **What Jarvis knows** section, at `/settings/memory`. There is also a door from the conversation: when Jarvis saves a memory, the line under its reply reads "Saved under <group>", for example "Saved under Planning", with an **Undo** beside it. Tap "Saved under …" to open What Jarvis knows in the Pane on the right, with that memory marked. You can edit it, move it to another group or forget it there. A private detail's line reads "Saved privately" and can't be tapped. Once a memory is forgotten, its line is plain text.

There is no form for adding a fact; you add facts by telling the assistant. Private details (below) are the one thing the section can also change: you can replace or forget them there.

## What you can do

- **Review.** Facts are grouped by where Jarvis uses them: **Everywhere** (used in every conversation, up to eight), **Planning**, **Money**, **Health**, **Food** and **Looked up** (used only when Jarvis searches). Each group has a line saying when it is used. Each fact shows where it came from, such as "You told me" or "Learned from your journal", and a schedule shows its next occurrence. The "Money" group holds spending values distilled from purchase comments.
- **Rules.** A rule you tell Jarvis, such as "no screens after 10pm on weekdays", is kept as a rule and can apply to set weekdays. A rule that names a daily focus time, such as "focus 4 hours a day", sets your daily focus target.
- **Private.** Details Jarvis uses only to open your locked statements (see below) are listed apart as "<label> · hidden", for example "Date of birth · hidden". Tap **Show** to see a value, and **Hide** to put it away again. It shows until you tap Hide, show another, switch tabs or leave, or 30 seconds pass. You can also **Replace** one (a masked box) or **Forget** it. The box shows how to type the detail, such as DD/MM/YYYY for a date of birth; a date also works as "7 Apr 1990". If Jarvis can't read what you typed, it says how to type it.
- **Edit.** Change a fact's text, or move it to another group, in place.
- **Forget one.** Remove a single fact. This can't be undone. Forgetting a private detail shows an **Undo** toast instead.
- **Pause learning.** Switch off "Let Jarvis remember things from our conversations" and no new facts are saved. What it already knows stays until you forget it.
- **Forget everything.** The **Forget everything** button asks you to confirm, then removes all facts. This can't be undone. The assistant can't do this for you.

## Private facts

Some things are too sensitive to leave lying around, yet Jarvis needs them to open locked bank, card, loan and fund statements for you. These are **private facts**: your first and last name, date of birth, PAN and mobile number, each card's last four digits, a bank's customer ID and, only as a last resort, a statement's own password.

- They are kept encrypted. Jarvis uses them only to build statement passwords. It never sends them to the AI model, and the assistant never sees or says a value. Asked, it can say only that a detail is known, and points you to **Show** in Settings › What Jarvis knows. Only you can see a value, one at a time, by tapping Show on its own row.
- You rarely add them yourself. When a locked statement needs one, the notification bell asks for just that detail, with a masked box you answer in place. See [Today](/modules/today/).
- You can also say one in the conversation, such as "my PAN is ...". Jarvis saves it privately, says it saved it, and hides the value in that message. The assistant doesn't take a card's last four digits or a customer ID this way; the bell asks for those.
- Forget one and Jarvis asks again the next time a statement needs it. If Jarvis learns a better format for your statements, it keeps the format, not your details.
- With learning paused, saying a private fact in the conversation is not saved either.

## Ask Jarvis

- "Remember that the maid comes Tuesdays and Fridays around 10."
- "What do you know about me?"
- "Forget the fact about my old gym."
- "Correct that: the maid now comes on Mondays."
- "My date of birth is 7 April 1990." Saved privately, and masked in the conversation.

The assistant can remember, list, update and forget single facts, with an "Undo" on each. It can't change the pause switch; use Settings. See [trust and privacy](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Fact**: one remembered thing, in your words.
- **Private fact**: a detail kept encrypted and used only to open locked statements. Its value stays hidden until you tap Show.
- **Provenance**: the line saying where Jarvis learned it.
