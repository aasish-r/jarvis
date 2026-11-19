---
title: What Jarvis knows
description: The durable facts Jarvis remembers about you, and how to review, correct or forget them.
sidebar:
  order: 14
covers:
  - backend/app/domains/memory/**
  - backend/app/ai/capabilities/memory.py
  - frontend/src/components/MemoryPanel.tsx
  - frontend/src/viewComponents/MemoryListView.tsx
  - frontend/src/hooks/useMemories.ts
  - frontend/src/pages/Settings.tsx
---

Jarvis remembers lasting facts you tell it, in your own words: a person, a recurring schedule, a preference. It recalls them in later conversations so you don't repeat yourself. You can read, correct and forget every one.

## Where to find it

In **Settings**, at `/settings`, in the **Memory** section ("What Jarvis knows"). There is no form for adding a fact; you add facts by telling the assistant.

## What you can do

- **Review.** Facts are grouped as "People & home", "Rhythms & schedules", "Preferences", "Money" and "Other". Each shows where it came from, such as "You told me" or "Learned from your journal", and a schedule shows its next occurrence. The "Money" group holds spending values distilled from purchase comments.
- **Edit.** Change a fact's text, category or schedule in place.
- **Forget one.** Remove a single fact. This can't be undone.
- **Pause learning.** Switch off "Let Jarvis remember things from our conversations" and no new facts are saved. What it already knows stays until you forget it.
- **Forget everything.** The **Forget everything** button asks you to confirm, then removes all facts. This can't be undone. The assistant can't do this for you.

## Ask Jarvis

- "Remember that the maid comes Tuesdays and Fridays around 10."
- "What do you know about me?"
- "Forget the fact about my old gym."
- "Correct that: the maid now comes on Mondays."

The assistant can remember, list, update and forget single facts, with an "Undo" on each. It can't change the pause switch; use Settings. See [trust and privacy](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Fact**: one remembered thing, in your words.
- **Provenance**: the line saying where Jarvis learned it.
