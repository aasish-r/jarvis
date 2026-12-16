---
title: Mental health and focus
description: See how your focus went, get paused when a tracked app pulls you away during a focus block, and connect your browser and phone.
sidebar:
  order: 8
covers:
  - backend/app/domains/mental/**
  - backend/app/domains/wellbeing/**
  - frontend/src/pages/Focus.tsx
  - frontend/src/components/focus/**
  - frontend/src/components/WellbeingBrowserCard.tsx
  - frontend/src/components/WellbeingAndroidCard.tsx
  - frontend/src/components/WellbeingDevicesCard.tsx
  - frontend/src/components/WellbeingTrackedItemsCard.tsx
  - frontend/src/components/WellbeingEraseCard.tsx
  - extension/**
  - mobile/android-wellbeing-app/**
---

The Focus page coaches you on how your focus is going. It shows your week, what pulled you away during focus blocks, the one change you set in your Weekly review and one thing to try next. When a tracked app or site opens during a focus block, Jarvis pauses and asks what pulled you there. The attention data comes from the Chrome extension and the Android app.

## Where to find it

Top nav: **Reflect**, then **Focus**, beside Journal. The address is `/focus`. Old `/mental-health` links redirect there. Tracking your body and conditions is on the [Health page](/modules/whole-health/). Connecting your browser and phone happens in **Settings**: pairing in **Connections** (`/settings/connections`), and what is tracked in **Digital wellbeing** (`/settings/wellbeing`).

## What you can do

- **Switch between Day, Week and Month.** The page opens on Day. The arrows step back and forward (a day cannot go past today). Every change is against the previous period over the same days, so a week in progress is compared with the same days of the last one.
- **Read the figures.** A block you deleted is not counted anywhere on this page, and it is not counted as dropped. Focused time, days on target, opens during focus, follow-through (blocks done and dropped, as counts) and your average check-in focus rating.
- **Read "This week's change".** The change you set in your Weekly review, with how it is going since, as plain counts.
- **Read the Day.** The day's focused time against your target, blocks, opens during focus and time outside focus; a 07:00 to 23:00 "Plan and worked" timeline with each block's planned and worked time; the day's pauses with your answers; and "Next to try". A running block shows as a marker only: Finish is the chip in the top bar. A past day with no focus says so.
- **See "Where your time went".** Tracked-app time *outside* focus blocks. It is neutral: only use during a focus block counts as distraction.
- **Read "Why you opened them during focus".** Once you have answered ten pauses, your answers group into themes in your own words, each with one of your answers as a quote and one idea: make it next week's change, ask Jarvis, or mark the app as used for work.
- **Try "Next to try".** After about two weeks of history Jarvis offers one pattern with its sample size. Accepting it carries it into your next Weekly review.
- **Move your target.** After four of five weekdays on or off target, the Target strip offers a 15-minute raise or step-down. Nothing changes until you accept.
- **Review "What works for you".** Lessons you kept about focus.

## The pause

While a focus block is running, opening a tracked app on your phone or a tracked site in Chrome shows "What pulled you here?". You can go **Back to work**, **Skip**, tap one of your usual reasons or type your own. Nothing is blocked: every choice lets the app open, and an answer opens it for 5 minutes without asking again. Jarvis replies with one next step.

- Outside a focus block nothing pauses or asks. A deleted block no longer counts as one, so a pause is never tied to it.
- Meetings never pause.
- An app or site marked **Used for work** never pauses and is never distraction.

In **Settings › Digital wellbeing** each tracked item has **Pause during focus** and **Used for work** switches.

## Connect your devices

In **Settings › Connections** you will find a "Browser extension" card and an "Android phone" card. Each has a "Generate pairing code" button. Codes work once and expire after 10 minutes. The phone also needs Usage Access granted before it can sync. A "Devices" card there lists what is linked.

Some defaults to know:

- Jarvis tracks a default list of attention-risk sites and apps. You can change that list in the tracked items card under **Settings › Digital wellbeing**.
- Page titles are captured by default. You can turn that off per site.
- A paired device holds a credential that works like a key to your account, so only pair devices you own. Removing a device revokes it.
- "Erase all wellbeing data" deletes all of your events, devices, pauses and tracked settings. It can't be undone.

More in [trust and privacy](/start/trust-and-privacy/).

## Ask Jarvis

Ask "how was my focus this week?" (or "last week", "this month"). Jarvis answers in words from the same numbers the page shows: focused time against your target, distraction during focus with the top app, the top pause theme and this week's change. The old focus habits checklist is gone; a journal entry no longer ticks anything.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Distraction**: tracked-app or site use during a focus block. Use outside focus is not distraction.
- **Pause**: the question that appears during focus when a tracked app opens.
- **Used for work**: a tracked app or site that never pauses and is never distraction.
- **Next to try**: the one pattern Jarvis offers from your recent focus.
- **Pairing code**: a one-time code that links the extension or phone app to your account.
