---
title: Whole health
description: Keep a timeline of physical and mental health concerns, prepare a visit brief, and share a read-only view with someone you trust.
sidebar:
  order: 9
covers:
  - backend/app/domains/health/**
  - backend/app/domains/health_connect/**
  - backend/app/ai/capabilities/health.py
  - frontend/src/pages/WholeHealth.tsx
  - frontend/src/pages/HealthAccess.tsx
  - frontend/src/pages/HealthVisitBrief.tsx
  - frontend/src/components/HealthQuickLog.tsx
  - frontend/src/components/HealthCycleRail.tsx
  - frontend/src/components/HealthProfileSelector.tsx
  - frontend/src/components/HealthAccessPanel.tsx
  - frontend/src/components/VisitBriefBuilder.tsx
  - frontend/src/components/VisitBriefPrint.tsx
  - frontend/src/components/HealthSuggestionCard.tsx
---

Whole health is a timeline of your physical and mental concerns, each with dated entries. You can prepare a brief for an appointment and share a read-only view with a family member or caregiver.

## Where to find it

Top nav: **Health** → **Wholistic Health View**. The address is `/health`. Two related pages have no nav item:

- The visit brief, at `/health/visit-brief`. You reach it from the "Prepare a visit brief" button on the main page.
- Sharing, at `/health/access`. Nothing in the app links to it, so you open it by typing that address.

## What you can do

- **Log a concern.** Press "+ Log concern" and choose "Physical" or "Mental". You are asked "What are you noticing?" or "How are you feeling?". Save with "Save issue" or "Save feeling". Mental concerns use categories such as "Anxiety and stress", "Mood and emotions", "Sleep", "Energy and motivation" and "Attention and thought". You can add attachments. Text you type may be processed by an AI model to turn it into a structured entry and to match it to an existing concern.
- **Read the timeline.** Filter by "Show" (All, Physical, Mental) and set a date range with "From" and "To". It defaults to the last 7 days. Each card shows the concern, its dates, severity, whether it is open or resolved, and who added it.
- **Check the archive.** "View archive" shows resolved concerns.
- **See cycle context.** If you are allowed to see period data, a cycle strip appears. It comes from your phone's Health Connect sync.
- **Prepare a visit brief.** Choose a title, an appointment date and a range, tick the open concerns to include, and press "Create brief". You can then save edits, "Regenerate brief", or "Print". Options include "Include cycle timing", "Include interventions", "Include excerpts" and images.
- **Switch profile.** The "Health profile" selector lists "Your health" and anyone's record shared with you.

You can add entries here, but the screen has no way to edit, resolve, merge or delete a concern.

## Share your record

On the sharing page, enter an email, choose an access level (Viewer, Contributor or Manager) and a separate level for period data, then press "Invite". The person needs a Jarvis account. They see the invitation under "Shared health profiles" and press "Accept".

- Viewers can see records. Contributors can also add entries. Managers can also manage records and visit briefs.
- Shared access hides attachments and source excerpts. Shared viewers can't put cycle timing, excerpts or attachments into a brief.
- Shared viewers do see who added each entry.

## Health Connect

If you use the Android app, it can send steps, workouts, sleep and cycle data through Health Connect. Workouts and steps appear on the [Fitness page](/modules/fitness/). Only a device you paired can send this data.

## Ask Jarvis

- "How are my health issues looking lately?"
- "What health concerns have I had in the last month?"

These are read-only answers and just answer, with no confirmation. The assistant reads only your own record, never a shared one, and leaves out notes and source excerpts. It can't add or change anything in your health record, can't read cycle data and can't share your record. Use the screens above for those.

See [everything the assistant can do](/assistant/capabilities/) and [trust and privacy](/start/trust-and-privacy/).

## Words you'll see

- **Concern (issue)**: a physical or mental problem you are tracking over time.
- **Entry (occurrence)**: one dated note on a concern, with a severity.
- **Visit brief**: a printable summary of selected concerns for an appointment.
- **Shared profile**: someone else's record that you have been given access to.
