---
title: Mental health and focus
description: See how much of your focus went to distractions, tick off focus habits, and connect your browser and phone for attention data.
sidebar:
  order: 8
covers:
  - backend/app/domains/mental/**
  - backend/app/domains/wellbeing/**
  - frontend/src/pages/MentalHealth.tsx
  - frontend/src/components/MentalFocusDashboard.tsx
  - frontend/src/components/WellbeingBrowserCard.tsx
  - frontend/src/components/WellbeingAndroidCard.tsx
  - frontend/src/components/WellbeingDevicesCard.tsx
  - frontend/src/components/WellbeingTrackedItemsCard.tsx
  - frontend/src/components/WellbeingEraseCard.tsx
  - extension/**
  - mobile/android-wellbeing-app/**
---

This page is a focus dashboard for your day. It shows your focus target, how much attention went to distracting sites and apps, the focus habits you've ticked off, and a progress trend. The distraction numbers come from the Chrome extension and the Android app.

## Where to find it

Top nav: **Focus**, next to Planner. The address is `/focus`. Old `/mental-health` links redirect there. Tracking your body and conditions is on the [Health page](/modules/whole-health/). Connecting your browser and phone happens in **Settings**: pairing in **Connections** (`/settings/connections`), and what is tracked in **Digital wellbeing** (`/settings/wellbeing`).

## What you can do

- **Pick a day.** The "Day" field at the top is capped at today.
- **Read "Focus today".** It shows "Required focus" (or "Not set" if you have no target), "Today focus" (your planned focus blocks minus the time you were distracted in them) and "Distracted in focus" (it says "Clean" when that is zero). Your target comes from your guidelines, and a "Manage guidelines" link takes you there.
- **Manage rules.** The focus dashboard's "Manage rules" link opens **Settings › What Jarvis knows**, because your rules are memories. Edit or forget them there.
- **See "Day-wide distraction".** The sources that took your attention are ranked, using names such as YouTube or Instagram.
- **Tick "Focus habits".** Each habit is a chip you check off for the day. You start with "Phone away", "10m meditation" and "Site blocker on". Press "Manage" to add your own (type a habit title and press "Add") or hide one you don't want. A journal entry that says you did the thing, such as "meditated", can tick the matching habit for you. Sentences about intentions, like "should" or "tomorrow", don't count.
- **Watch "Progress".** It plots "Focus against target" and "Distracted in focus" over several weeks.

## Connect your devices

In **Settings › Connections** you will find a "Browser extension" card and an "Android phone" card. Each has a "Generate pairing code" button. Codes work once and expire after 10 minutes. The phone also needs Usage Access granted before it can sync. A "Devices" card there lists what is linked.

Some defaults to know:

- Jarvis tracks a default list of attention-risk sites and apps. You can change that list in the tracked items card under **Settings › Digital wellbeing**.
- Page titles are captured by default. You can turn that off per site.
- A paired device holds a credential that works like a key to your account, so only pair devices you own. Removing a device revokes it.
- "Erase all wellbeing data" deletes all of your events, devices and tracked settings. It can't be undone.

More in [trust and privacy](/start/trust-and-privacy/).

## Ask Jarvis

Jarvis doesn't log mood, meditation or other mental sessions, and it has no actions on this page. Your screen-time and attention data have no assistant access either; look at them here. A journal line like "meditated" still ticks the matching focus habit.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Required focus**: the daily focus target taken from your guidelines.
- **Distracted in focus**: time on distracting sites or apps during your focus time.
- **Focus habits**: simple daily checkboxes on this page. They are separate from the habits linked to goals in the planner.
- **Pairing code**: a one-time code that links the extension or phone app to your account.
