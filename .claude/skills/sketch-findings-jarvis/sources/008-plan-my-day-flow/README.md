---
sketch: "008"
name: plan-my-day-flow
question: "What does the 'Plan my day' trigger-to-result flow feel like (button placement, loading, transition)?"
winner: "A"
tags: [planner, ai-proposal, cta, loading, flow, phase-11]
---

# Sketch 008: Plan My Day Flow

## Design Question
Where does the "Plan my day" CTA live, how does loading feel, and how does the page transition from idle to proposal-active? The button placement and loading experience set the tone for the whole AI interaction.

## How to View
open .planning/sketches/008-plan-my-day-flow/index.html

## Variants
- **A: Rail CTA + Overlay Loading** — Gold button at top of reasoning rail (always visible). Loading shows a centered overlay card with spinner + message. After completion, button becomes "Replan" in outline style. Most prominent CTA placement.
- **B: Header CTA + Shimmer Loading** — Compact pill button inline with the date header. Loading shows shimmer placeholder blocks on the grid (like skeleton UI). Most spatially efficient — doesn't consume rail space.
- **C: Dark CTA + Subtle Loading** — Dark button at top of reasoning rail (matches Jarvis's primary button). Loading is just the button spinner — grid stays static. Most minimal loading treatment.

## What to Look For
1. **Click each button** to see the loading → result transition animated live
2. **CTA prominence**: Which placement makes "Plan my day" feel like the primary action?
3. **Loading feel**: Overlay (A) is confident but blocks the grid. Shimmer (B) hints at what's coming. Spinner-only (C) is fastest but least informative.
4. **Post-plan state**: After loading, the CTA becomes "Replan" — does the downgrade from primary to outline feel right?
5. **Smart autopilot vibe**: Which flow says "I've got this, just approve" vs "here's an option"?
