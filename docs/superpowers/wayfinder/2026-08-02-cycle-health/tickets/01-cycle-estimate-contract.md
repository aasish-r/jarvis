# Cycle estimate contract

Labels: `wayfinder:grilling`
Status: closed

## Question

Given the existing per-day bleeding log, which logged facts define a cycle start; how should the app estimate phase boundaries with sparse or inconsistent history; and exactly how should it communicate confidence, corrections, and unknown periods?

## Resolution

A cycle has explicit, editable **Period started** and **Period ended** dates. Optional daily bleeding detail may add context but never defines a start or end. With fewer than two logged starts, the calendar says **Building your estimate** and does not invent a personal cycle length. With two or more starts, it uses the median interval of the latest six completed cycles and recalculates whenever a start is added, edited, or removed.

The stable stored phase keys are `period`, `after_period`, `mid_cycle`, and `before_period`; display names can later change to clinical terms without migrating data. A confirmed start/end always defines `period`. For a cycle with an estimate, the seven days after its confirmed end are `after_period`, the seven days before the estimated next start are `before_period`, and the remaining days are `mid_cycle`. Every inferred label says estimated; it is not a fertility, contraception, pregnancy, diagnostic, or causal signal.
