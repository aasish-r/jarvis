---
title: Journal and reflections
description: Write a daily entry; Jarvis reads it, notes what it did in the margin, and asks a few questions.
sidebar:
  order: 11
covers:
  - frontend/src/pages/Journal.tsx
  - frontend/src/components/JournalEditor.tsx
  - frontend/src/components/JournalMargin.tsx
  - frontend/src/components/JournalPrompts.tsx
  - frontend/src/components/DailyReflection.tsx
  - frontend/src/components/WeeklyReflection.tsx
  - frontend/src/components/WeeklyReviewCoach.tsx
  - frontend/src/components/MonthlyReflection.tsx
  - frontend/src/components/JournalWeekStrip.tsx
  - frontend/src/components/JournalReflections.tsx
  - backend/app/domains/journal/**
  - backend/app/domains/coaching/digest.py
  - backend/app/domains/coaching/digest_router.py
  - backend/app/domains/daily_reflections/**
  - backend/app/domains/weekly_summaries/**
  - backend/app/domains/monthly_reflections/**
  - backend/app/ai/journal_reader.py
  - backend/app/ai/capabilities/journal.py
  - backend/app/ai/capabilities/reflections.py
---

The Journal is a free-text page for each day. Write what happened. When you pause, Jarvis reads the new lines, does what they say is done or decided, and puts a note in the margin beside each line it acted on. A few questions sit above or below the entry for you to answer if you want to. Below the entry is one "Reflections" region with the daily, weekly and monthly reflections Jarvis writes.

## Where to find it

**Reflect**, then **Journal**, at `/journal`. The conversation stays on the left on desktop, or behind the conversation bar on mobile.

## What you can do

- **Pick a day.** A strip of the week (Monday to Sunday) sits above the entry, with a dot on each day that has an entry. Use the arrows to move a week, **Today** to come back, or the month button ("December 2026") to jump to any date.
- **Write.** Type in the editor ("Start writing…"). The entry saves as you type. The heading asks "How was today?" (or "How was that day?" for a past day).
- **Let Jarvis read it.** About a minute and a half after you stop typing, Jarvis reads only the lines that are new or changed. It acts on what you say is done or decided ("ran 5k before lunch", "let the passport go") with the same actions it uses in the Conversation. It ignores wishes and venting ("I should quit the gym, ugh"). If nothing changed since the last read, nothing happens.
- **Check the margin.** Each thing Jarvis took from the entry is a numbered note, packed one under another beside the entry, with a matching number on the line that caused it (on a narrow screen, tap "N things from this entry" under the editor). Point at or tab to a note and its line lights up, and the other way round. A note is one of:
  - **Done**, with **Undo**. Undo reverses what Jarvis did.
  - **needs your OK**, when the item was unclear or the action deletes or overwrites something. Tap one of the choices ("Saturday", "Sunday", "Leave it"), or **Approve** / **Reject**. You can also just keep writing: if a later line settles it ("Sunday, after lunch"), Jarvis applies it at the next read and the note becomes done.
  - **Undone** or **Left alone**, once you've undone it or declined it.

  Every note, in any state, has **Discuss**. It opens the Conversation and puts a reference to the note (its number, label and line) in the message box. Nothing is sent until you tell Jarvis what to do and send it. Ask it to accept, dismiss, or change something first ("add it for tomorrow morning instead"), and Jarvis settles the note and replies with one **Undo** that puts the note back as it was. If the note is already settled, Jarvis says so and changes nothing.
- **Answer a prompt.** While the entry is empty, up to three questions from Jarvis sit above the editor. Each names what it's about. Tap one and it's written into the entry as a "Jarvis asked" line; write your answer beneath it. Once the entry has text, the prompts you didn't use move below it, along with any question Jarvis asks about what you wrote. A question your later writing answers disappears at the next read.
- **Read a past day.** On a past day nothing applies by itself: everything Jarvis finds waits as a "needs your OK" note. If a past entry hasn't been read, use **Read this entry**.
- **Read "Reflections".** One region under the entry. "Your day" is the daily reflection Jarvis writes in the evening.
- **Read "Your week".** On a Sunday, the weekly summary and "Done that week" appear. The "Weekly review" card walks you through what happened, one pattern, one change and next week's behavior. The pattern can be about your focus, for example a time of day when your blocks stay clean or an app that keeps breaking them. If you chose "Make this next week's change" on the [Focus page](/modules/mental-health/), that pattern takes step 2 and its suggested change is filled in at step 3 for you to keep or rewrite. When last week's change held, the card offers **Keep it as a lesson**, which saves it as a Planning lesson in [What Jarvis knows](/modules/memory/).
- **Read "Your month".** On the 1st of a month, you see the reflection for the month before.

Nothing Jarvis does with your journal is posted into the Conversation, and notes and prompts change only after a read. Reflections are written by Jarvis on a schedule. You can read them, but you can't edit or request them.

## Ask Jarvis

- "Add to today's journal: good run this morning, tired after lunch."
- "What did I write on 3 November?"
- "Find my journal entries that mention my sister."
- "What was my reflection for yesterday?"
- "How was my week?"
- "What did my October reflection say?"

Jarvis can read, search and add to your journal, and read your reflections. It can't write or regenerate a reflection. Adding to the journal applies at once. Actions Jarvis takes from your entry follow the same rules as in the Conversation: most apply at once and can be undone, and anything that deletes or overwrites waits for your OK. See [trust and privacy](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Read**: Jarvis going over an entry's new lines after you pause.
- **Journal margin**: the notes beside your entry showing what Jarvis took from each line.
- **needs your OK**: a note waiting for a tap, or for a later line that settles it.
- **Prompt**: a question from Jarvis above or below the entry.
- **Jarvis asked**: a prompt you tapped, written into the entry so you can answer it.
- **Weekly review**: the four-step weekly check-in.
