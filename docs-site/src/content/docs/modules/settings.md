---
title: Settings
description: Your profile, how Jarvis coaches you, notifications, connections and device pairing.
sidebar:
  order: 15
covers:
  - frontend/src/pages/Settings.tsx
  - frontend/src/components/ProfileForm.tsx
  - frontend/src/components/ConsentPanel.tsx
  - frontend/src/components/CoachMethodsPanel.tsx
  - frontend/src/components/NotificationsPanel.tsx
  - frontend/src/components/GoogleCalendarPanel.tsx
  - frontend/src/components/Wellbeing*.tsx
  - backend/app/domains/settings/**
  - backend/app/domains/notifications/**
  - backend/app/domains/wellbeing/**
  - backend/app/domains/limitations/**
  - backend/app/ai/capabilities/settings.py
  - backend/app/ai/capabilities/limitations.py
---

Settings is where you set your preferences and connections: your body profile, what Jarvis knows, how hard it pushes, what it may read, notifications, Google Calendar, device pairing and digital wellbeing.

## Where to find it

Your name in the top bar opens a menu with **Settings** (at `/settings`) and **Log out**. On a phone, Settings is in the menu button's list. A rail on the left lists six sections, in this order: **You**, **What Jarvis knows**, **Coach**, **Notifications**, **Connections** and **Digital wellbeing**. Each entry has a one-line state under its name, such as "4 things · Learning on", "3 of 5 methods · Balanced", "Push on · 2 devices", your connected Google account or "Not connected", and "Tracking 6".

One section shows at a time, each at its own address: `/settings/you`, `/settings/memory`, `/settings/coach`, `/settings/notifications`, `/settings/connections` and `/settings/wellbeing`. `/settings` opens You. On a phone the rail is a list, and a section has an **All settings** control to go back to it. Moving between sections keeps the conversation open or collapsed, as you left it.

## What you can do

- **You.** Sex at birth, birth year and height, used to work out your fitness targets. Your name and timezone have no field here; tell the assistant to change them.
- **What Jarvis knows.** Review, correct and forget what Jarvis remembers. See [What Jarvis knows](/modules/memory/).
- **Coach.**
  - "What the coach may read" has switches for Journal, "Calendar and timetable", "Activity and health" and "Cycle". The last two are off until you allow them.
  - **Directness** sets how hard Jarvis pushes: Witness, Gentle, Balanced, Direct or Rigorous.
  - **Method** toggles let you switch off coaching styles: "Anchor it", "Shrink the step", "Name the obstacle", "Plan for the bad day" and "Start fresh". A few rules, such as "No shame mechanics.", are always on.
- **Notifications.** "Enable notifications" turns on push on this device. Channels are listed and you can remove one. A reminder that is more than 15 minutes late is dropped, not sent. The quiet signal that tells your phone a focus block started or ended is not a notification you see, and your push level does not affect it.
- **Connections.** Connect Google Calendar. Pair the Chrome extension or the Android app by choosing "Generate pairing code"; the code works once and expires after 10 minutes. "Linked devices" lists paired devices and lets you **Revoke** one.
- **Digital wellbeing.** Choose which sites and apps are tracked. Each has a **Pause during focus** switch and a **Used for work** switch; a work item never pauses and is never counted as distraction. See [Mental health and focus](/modules/mental-health/). "Erase all wellbeing data" wipes what paired devices sent, after a confirmation.

## Ask Jarvis

- "Set my coaching directness to Gentle."
- "What is my push level?"
- "Change my timezone to Asia/Kolkata."

Changes apply straight away with an "Undo". The assistant can't change what the coach may read, the coaching methods or the memory switch; use Settings. See [trust and privacy](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Things Jarvis couldn't do

When you ask for something Jarvis can't do, it records the request and tells you plainly that it can't help yet. Similar requests are merged and counted.

The list is for improving Jarvis, so there is no page for it.

## Words you'll see

- **Directness**: how firmly the coach pushes.
- **Limitation**: a request Jarvis couldn't fulfil.
