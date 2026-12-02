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
  - frontend/src/pages/Fitness.tsx
  - frontend/src/components/FitnessDayHeader.tsx
  - frontend/src/components/FitnessStatRow.tsx
  - frontend/src/components/FitnessCaptureBox.tsx
  - frontend/src/components/DayMealsList.tsx
  - frontend/src/components/DayWorkoutsList.tsx
  - frontend/src/components/DietChart.tsx
  - frontend/src/components/WorkoutHeatmap.tsx
  - frontend/src/components/ProfileSetupBanner.tsx
  - frontend/src/viewComponents/WeightTrendView.tsx
  - frontend/src/viewComponents/DeficitView.tsx
  - frontend/src/viewComponents/NutritionLogView.tsx
---

This is where you keep a daily record of what you ate, how you moved and how much you weigh. You pick a day, log things in plain language, and read trend charts underneath. Meals live on this page too. There is no separate meals screen. Sleep has no screen at all: you log and review it by talking to the assistant.

## Where to find it

Top nav: **Health** → **Physical**. The address is `/fitness`. The conversation sits on the left of every screen on desktop and behind the conversation bar on mobile.

## What you can do

- **Pick a day.** The week strip at the top lets you move between days. Dots mark days that have entries. A one-line digest shows, for example, "1,850 kcal eaten · 1 workout".
- **Log in plain language.** Type into the box ("Log a meal, weight, workout — natural language is fine.") and press **Capture**. Meals come back as pending cards you can **Approve**, edit or dismiss. Workouts and weigh-ins from the same text are reviewed in the review bell instead of on this page. Text you type here may be processed by an AI model to pull out the meals, workouts and weights.
- **Read the day's numbers.** Stat cards show **Weight** (with the change over 7 days), **Calories** (eaten against your target, and whether you are under or over), **Macros** (Protein, Carbs, Fat, Fiber) and **Activity burn**. A line below shows steps if your phone syncs them through Health Connect.
- **Manage the day's workouts.** Edit the exercise, duration, calories burned and notes, or delete a workout. Workouts imported from Health Connect can't be edited or deleted.
- **Manage the day's meals.** Meals are grouped into Breakfast, Lunch, Dinner and Snack. You can edit ingredients and amounts, mark a meal as a cheat meal, delete it, or press **Skip** on an empty slot (and **Undo skip** if you change your mind).
- **Complete your body profile.** If your profile is incomplete, a banner asks for it and takes you to **Settings › You**. Your calorie target depends on those inputs.
- **Read the trends.** The "Trends" section has its own ranges and does not follow the day you picked. It holds a weight trend, a calorie deficit view, an "Eaten vs target" chart with 7d, 30d and 90d toggles, and a workout heatmap.

## Sleep

Sleep has no screen of its own. You log it and review it through the assistant. You can give a bedtime, a wake time, a quality rating, or a nap. Ask for a summary of the last week (or up to 60 days) and the assistant reads it back. If you have a paired Android phone with Health Connect, it can also contribute sleep evidence in the background. Only summaries are kept, and only for 14 days.

## Ask Jarvis

- "I ran 5k in 28 minutes this morning."
- "I weighed 81.4 kg today."
- "I had chicken salad with rice for lunch."
- "Skip breakfast today."
- "Am I in a calorie deficit this week?"
- "Show my weight trend."
- "I went to bed at 11:30 and woke at 7."
- "How has my sleep been this week?"

Logging applies straight away and shows an "Undo" button. Deleting a workout, a meal or a sleep entry shows a Confirm card with **Approve** and **Reject**. See [how Jarvis asks before acting](/start/trust-and-privacy/). The assistant can't read your body profile on this page's behalf, and the weight and deficit charts it shows are the same ones you see here.

See [everything the assistant can do](/assistant/capabilities/).

## Words you'll see

- **Deficit**: calories eaten minus calories your body and activity use. Under your target is a deficit; over is a surplus.
- **Cheat meal**: a meal you flag so it is counted but marked as off plan.
- **Skip**: tells Jarvis you didn't eat that meal, so the slot isn't left looking empty.
- **Health Connect**: the Android feature that lets your phone share steps, workouts and sleep with Jarvis.
