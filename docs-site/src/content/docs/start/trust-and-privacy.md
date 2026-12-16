---
title: How Jarvis asks before acting
description: How Jarvis handles risk, undo, confirmation and your data.
sidebar:
  order: 3
covers:
  - backend/app/ai/trust.py
  - backend/app/domains/assistant_actions/**
  - backend/app/domains/audit/**
  - backend/app/core/pending.py
  - frontend/src/viewComponents/ConfirmationCard.tsx
  - frontend/src/components/AssistantConversation.tsx
---

Jarvis can change things in your account, so every action it can take has a risk level. The level decides whether it just does it, does it with an undo, or waits for you.

## Three kinds of action

- **Questions just answer.** Reading your tasks, money or journal changes nothing.
- **Ordinary changes apply straight away, with Undo.** Adding a task, moving a block or logging an expense happens immediately. An **Undo** button, worded for the action, appears under the assistant's message. Use it and the change is reversed. A few changes, such as adding to your journal, cannot be undone, so they show no button.
- **Deletes and hard-to-reverse changes wait for you.** Jarvis never does these straight away. It shows a card titled **Confirm** that summarizes what will happen, with **Approve** and **Reject** buttons. The card appears inline in the conversation, on every page and in the phone drawer. If the conversation is folded away, a dot on its strip tells you one is waiting. Nothing happens until you press **Approve**. **Reject** discards the request. If you do not answer, the request expires after an hour.

Deleting something with the buttons on its own screen works differently. A task row or a note is removed at once, with no card, and an **Undo** toast brings it back. Asking Jarvis to delete something still waits for a **Confirm** card.

There is no global "let it do anything" switch. The Confirm card is the guardrail, and it applies every time.

## Checks on what Jarvis says

Jarvis is checked against claiming it did something it did not. If it says it made a change that no action actually performed, it takes the claim back and either makes the change properly or tells you it could not.

Every change the assistant makes is recorded in an audit trail on your account.

## Privacy basics

- **Your data is yours alone.** Everything is scoped to your account.
- **An AI model provider sees what it needs to answer.** To respond, Jarvis sends your messages and the records relevant to the question to an AI model provider.
- **You control what Jarvis remembers.** **Settings › What Jarvis knows** shows everything it remembers about you, and "Saved under …" under a reply opens it. You can edit any fact, forget it, or forget everything. You can also say "forget that." See [Memory](/modules/memory/).
- **You choose who sees your health record, and how much.** When you share it, you pick a level: a Viewer can only read, a Contributor can also add entries, and a Manager can also manage records and visit briefs. Period data has its own level. Attachments and source excerpts stay hidden from anyone you share with. See [Health](/modules/whole-health/).
- **Health writes by the assistant are narrow.** The only one is logging a symptom episode on your own health record, and it has an **Undo**. It never writes to a record shared with you. Editing, deleting, resolving and merging stay on the Health page. See [Health](/modules/whole-health/).
- **Some areas are closed to the assistant on purpose.** It cannot read your focus or screen-time data. See [What it deliberately doesn't do](/assistant/capabilities/#what-it-deliberately-doesnt-do).

## Paired devices

The Chrome extension and the Android app connect with a device token. That token lets the device send data to your account and use the conversation as you. Treat a paired device like a signed-in device. If you stop using one, open Settings › Connections and **Revoke** it under Linked devices.

The extension only sends activity for domains on an allowlist. When you pair, the allowlist starts with a set of defaults, and you can change what is tracked in Settings. Page titles are captured unless you turn **Titles** off for an item. Settings also has **Erase all wellbeing data**.
