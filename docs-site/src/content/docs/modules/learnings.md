---
title: Learnings
description: Keep the lessons you've learned, with dated evidence of following or drifting from them.
sidebar:
  order: 12
covers:
  - frontend/src/pages/Learnings.tsx
  - frontend/src/components/LearningDetailPanel.tsx
  - frontend/src/hooks/useLearningsPage.ts
  - backend/app/domains/learnings/**
  - backend/app/ai/capabilities/learnings.py
---

A learning is a lesson you want to keep and come back to, like "I do my best writing before noon". Each one can carry dated evidence that you followed it, drifted from it, or simply noticed it. Learnings come from you, from your journal, or from the assistant.

## Where to find it

**Reflect**, then **Learnings**, at `/learnings`. The conversation stays on the left on desktop, or behind the conversation bar on mobile.

## What you can do

- **Browse.** Each card shows the title, the reframe or lesson, an entry count, and chips "Followed", "Drifted" and "Noticed".
- **Add one.** Choose **+ New learning**, give it a title and lesson, and save.
- **Edit.** Select a card to change its lesson, reframe, trigger pattern, reminder and tags.
- **Add evidence.** Use **+ Add** under followed, drifted or noticed.
- **Archive.** **Archive** removes a learning from the active list. It isn't deleted.

## Ask Jarvis

- "Save it as a learning: I do my best writing before noon."
- "What learnings do I have?"
- "Do I already have a learning about pricing?"
- "Archive the learning about morning writing."

Jarvis can save, list and archive learnings. It can't edit one or add evidence; do that on the page. Archiving applies at once and can't be undone from the chat. A reference note isn't a learning; it belongs in Notes.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Learning**: a lesson with a title, tags and evidence.
- **Followed, Drifted, Noticed**: the three kinds of evidence.
