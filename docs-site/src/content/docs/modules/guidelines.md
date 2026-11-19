---
title: Guidelines
description: Set short standing rules that shape how Jarvis plans your days and gives advice.
sidebar:
  order: 13
covers:
  - frontend/src/pages/Guidelines.tsx
  - frontend/src/components/GuidelineCard.tsx
  - frontend/src/components/GuidelineModal.tsx
  - frontend/src/components/DowChipPicker.tsx
  - backend/app/domains/guidelines/**
  - backend/app/ai/capabilities/guidelines.py
---

A guideline is a short rule you set for yourself, like "sleep by midnight". Jarvis checks how your day actually went against the guidelines that apply that day, and marks each one kept or broken. A guideline can also set your daily focus target. You can mark one as a hard rule, and limit it to certain days of the week.

## Where to find it

`/guidelines`. It isn't in the top nav. You reach it from the Planner setup card, or from the link on the Mental focus dashboard. You can also ask the assistant to show your guidelines.

## What you can do

- **Add one.** Type it in the "Add a guideline" field and press Enter or **+ Add guideline**.
- **Edit one.** Change the text, pick the days it applies to, or turn on the hard-rule switch, then **Save changes**.
- **Make it hard or soft.** A hard rule is one you mean to keep without exception; Jarvis flags it as hard when it checks your day. A soft one is a preference.
- **Archive one.** It stops applying but its history stays.

## Ask Jarvis

- "Add a guideline: no screens after 10pm on weekdays."
- "What guidelines do I have?"
- "Make the no-caffeine rule a hard rule."
- "Archive my old gym guideline."

Changes apply straight away with an "Undo". See [trust and privacy](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Hard rule**: a guideline you mean to keep without exception.
- **Archive**: retire a guideline and keep its history.
