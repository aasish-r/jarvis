---
title: Settings
description: Your profile, how Jarvis coaches you, notifications, connections and device pairing.
sidebar:
  order: 15
covers:
  - frontend/src/pages/Settings.tsx
  - frontend/src/pages/Limitations.tsx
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

Settings is where you set your preferences and connections: your body profile, how hard Jarvis pushes, what it may read, notifications, Google Calendar, device pairing and memory.

## Where to find it

The gear in the top nav, at `/settings`. A sticky index jumps to Profile, Coaching, Notifications, Connections, Digital wellbeing and Memory.

## What you can do

- **Profile.** Sex at birth, birth year and height, used to work out your fitness targets. Your name and timezone have no field here; tell the assistant to change them.
- **Coaching.**
  - "What the coach may read" has switches for Journal, "Calendar and timetable", "Activity and health" and "Cycle". The last two are off until you allow them.
  - **Directness** sets how hard Jarvis pushes: Witness, Gentle, Balanced, Direct or Rigorous.
  - **Method** toggles let you switch off coaching styles: "Anchor it", "Shrink the step", "Name the obstacle", "Plan for the bad day" and "Start fresh". A few rules, such as "No shame mechanics.", are always on.
- **Notifications.** "Enable notifications" turns on push on this device. Channels are listed and you can remove one.
- **Connections.** Connect Google Calendar. Pair the Chrome extension or the Android app by choosing "Generate pairing code"; the code works once and expires after 10 minutes. "Linked devices" lists paired devices and lets you **Revoke** one.
- **Digital wellbeing.** Choose which sites and apps are tracked. "Erase all wellbeing data" wipes what paired devices sent, after a confirmation.
- **Memory.** Review what Jarvis knows. See [What Jarvis knows](/modules/memory/).

## Ask Jarvis

- "Set my coaching directness to Gentle."
- "What is my push level?"
- "Change my timezone to Asia/Kolkata."

Changes apply straight away with an "Undo". The assistant can't change what the coach may read, the coaching methods or the memory switch; use Settings. See [trust and privacy](/start/trust-and-privacy/).

See [everything the assistant can do](/assistant/capabilities/).

## Things Jarvis couldn't do

When you ask for something Jarvis can't do, it records the request and tells you plainly that it can't help yet. Similar requests are merged and counted.

Open the list from the menu under your name, then **Limitations**, at `/limitations`. Each row shows how often it came up, the request, and when it was first and last seen. Choose **Close** to remove one from the list; nothing else is affected. The assistant can record these but not list or close them.

## Words you'll see

- **Directness**: how firmly the coach pushes.
- **Limitation**: a request Jarvis couldn't fulfil.
