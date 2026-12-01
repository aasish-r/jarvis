---
title: What Jarvis knows
description: What Jarvis remembers about you, when it uses each memory, and how to review, correct or forget them.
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

Jarvis remembers lasting things you tell it, in your own words: a person, a recurring schedule, a preference, a rule you live by, a lesson you learned. It uses them in later conversations so you don't repeat yourself. You can read, correct and forget every one. Nothing Jarvis reads elsewhere, such as an email, a web page or a document, can create a memory.

## Where to find it

In **Settings**, at `/settings`, in the **Memory** section ("What Jarvis knows"). There is no form for adding a fact; you add facts by telling the assistant. Private details (below) are the one thing the section can also change: you can replace or forget them there.

## What you can do

- **Review.** Memories are grouped by when Jarvis uses them, each group under a one-line "used when" heading. Empty groups are hidden. Each row shows a label for its kind (rule, lesson, preference or fact) and where it came from, such as "You told me" or "Learned from your journal", or the words of yours it came from. A schedule shows its next occurrence. The "Money" group holds spending values distilled from purchase comments.
- **Private.** Details Jarvis uses only to open your locked statements (see below) are listed apart as "<label> · hidden", for example "Date of birth · hidden". Tap **Show** to see a value, and **Hide** to put it away again. It shows until you tap Hide, show another, switch tabs or leave, or 30 seconds pass. You can also **Replace** one (a masked box) or **Forget** it. The box shows how to type the detail, such as DD/MM/YYYY for a date of birth; a date also works as "7 Apr 1990". If Jarvis can't read what you typed, it says how to type it.
- **Edit.** Change a memory's text, schedule or group in place. The group picker is how you move a memory; there is no separate Move control. Moving one into Everywhere when it already holds 8 is refused until you move another out.
- **Forget one.** Remove a single fact. This can't be undone.
- **Pause learning.** Switch off "Let Jarvis remember things from our conversations" and no new facts are saved. What it already knows stays until you forget it.
- **Forget everything.** The **Forget everything** button asks you to confirm, then removes all facts. This can't be undone. The assistant can't do this for you.

## When Jarvis uses a memory

Each memory has a group, shown as "Used when":

| Group | When Jarvis uses it |
| --- | --- |
| **Everywhere** | In every conversation. There is room for 8. |
| **Planning** | When Jarvis plans, schedules or reads your day, tasks or goals. Adding a task to a list without scheduling it doesn't bring them in. |
| **Money** | When Jarvis looks at your money. |
| **Health** | When Jarvis looks at your health, fitness, sleep or mental focus. |
| **Food** | When Jarvis looks at your food. |
| **Looked up** | Only when Jarvis searches for it, for example "when does my passport expire?". |

Jarvis picks the group when it saves a memory and says which: "Saved under Planning". When unsure it picks the closest group, never Looked up. If you save a ninth Everywhere memory, Jarvis asks which of the eight should move to another group.

**Rules** are memories you want Jarvis to keep in mind, like "no meetings before 10" or "focus 4 hours a day". A rule is context, not a permission check: if you ask for a 9:00 meeting anyway, Jarvis mentions the rule once and books it. A rule can apply only on certain weekdays. Your daily focus target comes from the rules that apply that weekday. Once a day in the evening, Jarvis checks today's Planning rules against what happened. If one was broken, it raises one prompt in your journal; if every rule held, it says nothing.

**Lessons** are what you have learned, such as "I focus better before lunch". Jarvis saves one when your block feedback or journal entry states it, keeping your own words as the quote. It records no evidence of following or drifting from it.

## Private facts

Some things are too sensitive to leave lying around, yet Jarvis needs them to open locked bank, card, loan and fund statements for you. These are **private facts**: your first and last name, date of birth, PAN and mobile number, each card's last four digits, a bank's customer ID and, only as a last resort, a statement's own password.

- They are kept encrypted. Jarvis uses them only to build statement passwords. It never sends them to the AI model, and the assistant never sees or says a value. Asked, it can say only that a detail is known, and points you to **Show** in Settings › Memory. Only you can see a value, one at a time, by tapping Show on its own row.
- You rarely add them yourself. When a locked statement needs one, the notification bell asks for just that detail, with a masked box you answer in place. See [Today](/modules/today/).
- You can also say one in the conversation, such as "my PAN is ...". Jarvis saves it privately, says it saved it, and hides the value in that message. The assistant doesn't take a card's last four digits or a customer ID this way; the bell asks for those.
- Forget one and Jarvis asks again the next time a statement needs it. If Jarvis learns a better format for your statements, it keeps the format, not your details.
- With learning paused, saying a private fact in the conversation is not saved either.

## Ask Jarvis

- "Remember that the maid comes Tuesdays and Fridays around 10."
- "I don't take meetings before 10." Saved as a rule under Planning.
- "When does my passport expire?" Jarvis searches your Looked up memories.
- "What do you know about me?"
- "Forget the fact about my old gym."
- "Correct that: the maid now comes on Mondays."
- "My date of birth is 7 April 1990." Saved privately, and masked in the conversation.

The assistant can remember, search, list, update and forget single memories, with an "Undo" on each. It can't change the pause switch; use Settings. See [trust and privacy](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Memory**: one remembered thing, in your words. Its kind is a label: rule, lesson, preference or fact.
- **Group** ("Used when"): Everywhere, Planning, Money, Health, Food or Looked up; it decides when Jarvis uses the memory.
- **Rule**: a memory Jarvis keeps in mind, as context and not a permission check.
- **Lesson**: something you learned, saved with your own words as the quote.
- **Private fact**: a detail kept encrypted and used only to open locked statements. Its value stays hidden until you tap Show.
- **Provenance**: the line saying where Jarvis learned it.
