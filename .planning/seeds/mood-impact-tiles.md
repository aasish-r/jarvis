---
title: Mood-impact cross-domain tiles
trigger_condition: When Focus & Flow page is mature (in daily use, signals trustworthy) and the user starts asking "what's actually moving these scores?"
planted_date: 2026-05-21
status: dormant
---

# Mood-impact tiles (Focus page Rich iteration)

## Trigger

Activate when:
- Focus page v1 + Suggest+Bell wiring are shipped and in daily use
- User asks (in journal, conversation, or feature requests) what is actually shifting their focus/overwhelm scores
- 30+ days of cross-domain data exists so correlations are statistically meaningful

## What it is

Cross-domain correlation tiles that surface "X correlates with Y" patterns:

- "Yoga days → focus avg 7.4 vs 5.8 non-yoga (last 30d)"
- "Sleep <6h → energy avg 4.1 vs 7.0 baseline"
- "Days with >1h on attention-risk sites → mood avg 5.4 vs 6.8"
- "Morning walks → P1 completion rate 87% vs 62% on no-walk days"

## Why deferred from Focus v1

The user explicitly deferred this in /gsd:explore 2026-05-21. They picked "Lean" (4 phases, Mirror only) over "Rich" (which included these tiles). Reasons:

- Tiles need 30+ days of data to be meaningful — premature in v1
- Adds correlation/statistics work that distracts from the core "is the page useful at all" question
- Most insights from these tiles will repeat the AI narrative tiles — diminishing returns on the same data, different framing
- Mood was demoted from a core frame to a lagging indicator — these tiles re-elevate it

## Risk to manage

False-positive correlations are this feature's failure mode. With small sample sizes ("yoga days" might be only 8 of 30 days), 1-2 outlier days can flip a correlation. Implementation needs:

- Confidence thresholds (don't show a tile unless N≥X data points)
- Confidence indicators ("based on 12 days") so user can calibrate trust
- Ability to dismiss / hide tiles that feel wrong

## Related

- Concept: `.planning/notes/focus-page-concept.md`
- Prerequisite seed: `.planning/seeds/focus-flow-page.md`
- Adjacent (different page): could also live as Progress page tiles or Weekly Summary section. Decide at activation time.
