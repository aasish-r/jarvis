---
title: Fitness, meals and sleep
description: Log what you eat, how you move, your weight and your sleep, and watch the trends.
sidebar:
  order: 7
covers:
  - backend/app/domains/fitness/**
  - backend/app/domains/nutrition/**
  - backend/app/domains/foods/**
  - backend/app/domains/profiles/**
  - backend/app/domains/sleep/**
  - backend/app/ai/capabilities/fitness.py
  - backend/app/ai/capabilities/nutrition.py
  - backend/app/ai/capabilities/sleep.py
  - frontend/src/components/DayMealsList.tsx
  - frontend/src/components/DayWorkoutsList.tsx
  - frontend/src/components/health/HealthCardChart.tsx
  - frontend/src/components/health/HealthChartDialog.tsx
  - frontend/src/viewComponents/WeightTrendView.tsx
  - frontend/src/viewComponents/DeficitView.tsx
  - frontend/src/viewComponents/NutritionLogView.tsx
---

This is the record behind the Health page's Weight, Food, Sleep and Steps & workouts cards. You tell Jarvis what you ate, how you moved and how much you weigh, and the cards and charts update. There is no separate fitness, meals or sleep screen.

## Where to find it

Top nav: **Health**, at `/health`. The old `/fitness` address redirects there. The Jarvis conversation sits on the left of every screen on desktop and behind the conversation bar on mobile. On Health its box reads "Tell Jarvis what you ate, how you slept, or drop in a report…".

## What you can do

- **Log in plain language.** Tell Jarvis in the conversation ("I weighed 81.4 kg today", "chicken salad with rice for lunch", "ran 5k"). There is no capture box on the page. Text you type may be processed by an AI model to pull out the meals, workouts and weights. Replies name the day they were logged for.
- **Read the cards.** Under **Trends**, each card leads with a trend, not one day's figure. **Weight** shows your latest weigh-in. **Food** shows the average calories over the days you logged, against your target, with macros. **Steps & workouts** shows the active days over its 12 weeks, with steps from Health Connect if your phone syncs them. **Sleep** shows your average night. Each card has one chart with its range, which marks the day you picked, and a footer. Click a chart to open it large.
- **Look at a day.** The week strip above the cards picks a day (a dot marks a day with anything logged; **‹** and **›** move by a week, **Today** returns). The Day card below it lists that day's meals with kcal and protein totals, sleep, steps and workouts, and weight, with a muted line such as "No weigh-in" for anything missing.
- **Manage the day's workouts.** On the Day card, edit the exercise, duration, calories burned and notes, or delete a workout. Workouts imported from Health Connect can't be edited or deleted.
- **Manage the day's meals.** On the Day card, meals are listed one after another with their calories, and each can be deleted. A skipped meal shows as "Dinner — skipped" with **Undo skip**. To change a meal's ingredients or amounts, mark it as a cheat meal, or skip a meal you didn't eat, tell Jarvis.
- **Pin or hide a card.** Use the **⋯** menu on the card.
- **Follow a goal.** A [goal](/modules/goals/) with a measure (weight, sleep, steps, workouts or kcal) leads its card with a target line, progress and pace.
- **Set your body profile.** Your calorie target depends on your body profile, which you set in **Settings › You**.

## Sleep

Sleep has a card on the Health page, and you log it through the assistant. You can give a bedtime, a wake time, a quality rating, or a nap. Ask for a summary of the last week (or up to 60 days) and the assistant reads it back. The Sleep card shows the same data. If you have a paired Android phone with Health Connect, it can also contribute sleep evidence in the background. Only summaries are kept, and only for 14 days.

## Ask Jarvis

- "I ran 5k in 28 minutes this morning."
- "I weighed 81.4 kg today."
- "I had chicken salad with rice for lunch."
- "Skip breakfast today."
- "Am I in a calorie deficit this week?"
- "Show my weight trend."
- "I went to bed at 11:30 and woke at 7."
- "How has my sleep been this week?"

Logging applies straight away and shows an "Undo" button. The reply names the day, for example "for today, Wed Dec 2". Deleting a workout, a meal or a sleep entry shows a Confirm card with **Approve** and **Reject**. See [how Jarvis asks before acting](/start/trust-and-privacy/). The assistant can't read your body profile for you, and the weight and deficit charts it shows are the same ones you see on Health.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Deficit**: calories eaten minus calories your body and activity use. Under your target is a deficit; over is a surplus.
- **Cheat meal**: a meal you flag so it is counted but marked as off plan.
- **Skip**: tells Jarvis you didn't eat that meal, so the slot isn't left looking empty.
- **Health Connect**: the Android feature that lets your phone share steps, workouts and sleep with Jarvis.
