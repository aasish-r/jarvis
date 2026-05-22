---
title: Remember and re-log previous meals
created: 2026-05-20
source: user request
type: feature
---

## Idea

When a user says something like "had yesterday's salad again" or "same breakfast as Monday", the system should recognize this as a reference to a previously logged meal and re-log it (with the same ingredients, portions, and macros) for today.

## Why

Reduces friction for repetitive meals — users shouldn't have to re-describe the same thing every day.

## Open Questions

- Should it copy the meal exactly, or allow quick edits (e.g., "yesterday's salad but more paneer")?
- Lookup strategy: fuzzy match on recent meals by name/ingredients? Explicit "save as template" action?
- How far back should it look? Last 7 days? All time?
- Should it integrate with the food library (Phase 2) or be a separate meal-template concept?
