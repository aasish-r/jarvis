---
title: Health
description: One calm Health page with cards for weight, food, sleep, activity and conditions, plus visit briefs and read-only sharing.
sidebar:
  order: 9
covers:
  - backend/app/domains/health/**
  - backend/app/domains/health_connect/**
  - backend/app/health_page/**
  - backend/app/ai/capabilities/health.py
  - frontend/src/pages/Health.tsx
  - frontend/src/components/health/**
  - frontend/src/components/HealthPrompts.tsx
  - frontend/src/pages/HealthAccess.tsx
  - frontend/src/pages/HealthVisitBrief.tsx
  - frontend/src/components/HealthProfileSelector.tsx
  - frontend/src/components/HealthAccessPanel.tsx
  - frontend/src/components/VisitBriefBuilder.tsx
  - frontend/src/components/VisitBriefPrint.tsx
  - frontend/src/components/HealthSuggestionCard.tsx
---

The Health page is one calm column. It brings together your weight, food, sleep, steps and workouts, and any conditions you are tracking. You don't fill in forms here. You tell Jarvis in the conversation, and the page builds its cards from what you have logged.

## Where to find it

Top nav: **Health**. The address is `/health`. The old Physical page (`/fitness`) now redirects here. The old Mental page moved to **Focus** (see [Mental health and focus](/modules/mental-health/)).

Two related pages have no nav item:

- The visit brief, at `/health/visit-brief`. Start one from the profile pill's menu ("Prepare a visit brief…"); an existing brief opens from its visit in "Needs attention" or from a condition card's footer.
- Sharing, at `/health/access`. Open the profile pill at the top of the page and choose the sharing option.

## What the page shows

- **Needs attention.** Up to three items, and only when something needs it: a visit within 7 days, a health goal that is behind pace, or a condition that is getting more frequent. When nothing needs you, this section is not there.
- **The week strip.** Seven day pills ending today, under Needs attention. A dot marks a day with anything logged. **‹** and **›** move the picked day by a week, and **Today** brings you back. The picked day is in the address, for example `/health?day=2026-12-02`, so you can bookmark or share it.
- **The Day card.** One card lists everything logged on the picked day, right there: meals with kcal and protein totals, sleep, steps and workouts, weight, condition episodes and the cycle line. A kind with nothing logged gets a muted line such as "No weigh-in". A skipped meal reads "Dinner — skipped" with **Undo skip**.
- **Trends.** Under this heading sit the Health cards. Each is worked out from your data. You get **Weight**, **Food**, **Sleep**, **Steps & workouts**, one card for each open condition, and a **Cycle** card if your phone sends cycle data through Health Connect. A card has a title, a trend headline, one sentence, one chart with its range, and a footer. The headline is a trend, never one day's figure: Weight shows your latest weigh-in, Food the average over the days you logged, Sleep the average night, Steps & workouts the active days over its 12 weeks, and a condition its episodes this week.
- **Hidden** and **Resolved.** One line each, so you can bring back a card you hid or look at conditions you have resolved.

If you have no health data yet, the page shows a single day-one card instead.

## What you can do

- **Archive a card.** Each card has a **⋯** menu with "Archive". An archived card moves to the **Hidden:** line, and **Show** brings it back. A condition's menu also has **Done** (it moves to the **Resolved:** line, and **Reopen** brings it back) and **Delete** (it goes at once with an **Undo** toast; its episodes are kept, so Undo restores everything).
- **Read a chart.** Charts keep their true proportions and show a date axis, the low, high and latest readings, your target as a dashed line and, for weight, the 7-day average. The picked day is marked in each chart. Hover a point, or focus the chart and use the arrow keys, to read one day. Click the chart, or press Enter, to open it large; Weight there has 30 days, 90 days and 1 year.
- **Keep notes on a condition.** A condition shows its notes, latest 3 first; **N earlier notes** shows the rest in place and **Show fewer** folds them. **Add a note** records an episode for today with that note.
- **Correct a day.** Pick the day in the week strip. On its Day card you can delete a meal, undo a skipped meal, and edit or delete a workout. Workouts that came from Health Connect can't be edited or deleted. For anything else about a meal (ingredients, amounts, a skip), tell Jarvis.
- **Manage a condition.** Condition cards have **Episodes ▾**. Use it to edit or delete episodes, or merge the condition into another condition.
- **Follow a health goal.** A goal with a measure (weight, sleep, steps, workouts or kcal) leads its card with a target line, your progress, your pace and its habits. Make goals on the [Goals](/modules/goals/) page.
- **Switch profile.** The profile pill at the top switches between your record and anyone's record shared with you.
- **Prepare a visit brief.** Choose a title, an appointment date and a range, tick the open conditions to include, and press "Create brief". You can then save edits, "Regenerate brief", or "Print". Options include "Include cycle timing", "Include interventions", "Include excerpts" and images.

## Tell Jarvis

Entry happens in the Jarvis conversation, not on the page. On Health the box reads "Tell Jarvis what you ate, how you slept, or drop in a report…". Up to three prompts sit above it. Text you type may be processed by an AI model to pull out meals, weights, workouts, sleep or condition notes.

Jarvis can log a condition episode for your own record. The reply names the condition and the day, for example "for today, Wed Dec 2", and shows an **Undo** button. Logging replies always name the day they apply to.

## Share your record

On the sharing page, enter an email, choose an access level (Viewer, Contributor or Manager) and a separate level for period data, then press "Invite". The person needs a Jarvis account. They see the invitation under "Shared health profiles" and press "Accept".

- A shared viewer sees condition cards only. They see the Cycle card only if they have period access.
- Viewers can see records. Contributors can also add entries. Managers can also manage records and visit briefs.
- Shared access hides attachments and source excerpts. Shared viewers can't put cycle timing, excerpts or attachments into a brief.
- Shared viewers do see who added each entry.

## Health Connect

If you use the Android app, it can send steps, workouts, sleep and cycle data through Health Connect. They feed the Steps & workouts, Sleep and Cycle cards. See [Fitness, meals and sleep](/modules/fitness/). Only a device you paired can send this data.

## Ask Jarvis

- "How are my health issues looking lately?"
- "What health concerns have I had in the last month?"
- "My migraine came back this morning."

Questions are read-only and just answer, with no confirmation. The assistant reads only your own record, never a shared one, and leaves out notes and source excerpts. It can log an episode in your own record, with Undo. It can't read cycle data and can't share your record. Use the sharing page for that.

See [everything the assistant can do](/assistant/capabilities/) and [trust and privacy](/start/trust-and-privacy/).

## Words you'll see

- **Condition**: a physical or mental problem you are tracking over time. It has one card.
- **Episode**: one dated note on a condition, with a severity.
- **Needs attention**: the short list at the top of the page.
- **Visit brief**: a printable summary of selected conditions for an appointment.
- **Shared profile**: someone else's record that you have been given access to.
