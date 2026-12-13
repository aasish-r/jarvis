---
title: Rules
description: Standing rules you tell Jarvis, kept in What Jarvis knows, that shape how it plans your days.
sidebar:
  order: 13
covers:
  - backend/app/domains/memory/**
  - backend/app/ai/capabilities/memory.py
  - frontend/src/components/MemoryPanel.tsx
  - frontend/src/viewComponents/MemoryListView.tsx
  - frontend/src/types/memories.ts
---

A rule is a short standing rule you give Jarvis, like "sleep by midnight" or "no screens after 10pm on weekdays". Jarvis keeps it as a **rule** memory, in the **Planning** group of What Jarvis knows. Rules used to be Guidelines, with their own page. That page is gone, and its rules moved here.

## Where to find it

There is no Guidelines page. Rules are in **Settings › What Jarvis knows**, at `/settings/memory`, under **Planning**. See [What Jarvis knows](/modules/memory/).

## What you can do

- **Add one.** Tell Jarvis, in the conversation. There is no form for it.
- **Give it days.** A rule can apply only on set weekdays, such as Monday to Friday. A rule with no days applies every day.
- **Change it.** Edit the text, or move it to another group, in What Jarvis knows.
- **Remove it.** Forget it there. This can't be undone.
- **Set a focus target.** A rule that names a daily focus time, such as "focus 4 hours a day", sets your daily focus target for the days it applies to.

Hard and soft rules are no longer separate. A rule is a rule.

## Ask Jarvis

- "Remember a rule: no screens after 10pm on weekdays."
- "What rules do I have?"
- "Correct that: the no-caffeine rule starts at noon."
- "Forget my old gym rule."

Saving, changing and forgetting a rule apply straight away with an "Undo". See [trust and privacy](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Rule**: a standing rule you stated, kept as a memory of kind rule.
- **Planning**: the group of memories Jarvis uses when it plans or schedules.
