# Cycle health context design

## Intent

Make period tracking useful for personal health management beyond bleeding days: quickly record a period, retain optional bleeding detail and separate physical/mental check-ins, and review direct date-relative cycle timing without diagnosis, causality, or fertility features.

## Approved experience

- **Physical Health → Period** remains the only editable cycle surface. It shows the existing month calendar plus explicit, editable **Period started** and **Period ended** actions.
- A selected day offers optional bleeding amount, a small set of Physical and Mental quick picks, and a note. The quick picks create ordinary, separately owned `HealthOccurrence` records on that date; they never create a period-symptom history.
- With fewer than two starts, show **Building your estimate**. With two or more, calculate a personal interval from the median of the latest six start-to-start intervals and recalculate after every correction.
- Store neutral keys (`period`, `after_period`, `mid_cycle`, `before_period`), but show direct language: **During your recorded period**, **3 days after your recorded period ended**, or **6 days before your estimated next period**. Confirmed data and estimates must look different.
- **Whole Health** adds a compact date-range cycle-context card above its existing factual timeline. Individual timeline records retain their physical/mental ownership and use only direct date-relative metadata.
- **Visit briefs** default to cycle timing included. The existing `include_period_overlap` field remains the backwards-compatible persisted switch, but the UI says **Include cycle timing** and lets the user turn it off. Generated content lists confirmed dates and direct timing only.

## Data and API

- Add `menstrual_cycles`: `id`, `user_id`, `start_date`, nullable `end_date`, timestamps; unique user/start date and `end_date >= start_date`. Only the authenticated female-profile user can read or write it, matching the existing period route.
- Add cycle start/end create-or-update/delete operations beneath `/api/health/period`; reject future dates and overlapping completed ranges.
- Add a range cycle-context read model consumed by Period and Whole Health. It returns recorded period ranges, per-date context, estimated-next-period information only when at least two starts exist, and an explicit confidence state (`building` or `estimated`).
- Extend the existing health timeline response with nullable cycle-context display metadata; use the shared period service rather than duplicating date math in the frontend.
- Reuse `POST /api/health/occurrences` for selected quick picks. The Period tab saves a maximum of one physical and one mental direct occurrence, with the selected date and the existing domain category vocabulary. A failed save stays visible for retry and does not claim a combined save succeeded.

## Safety and non-goals

- Patient-reported records and clearly labelled estimates only; no causal/clinical language.
- No ovulation, fertility, contraception, pregnancy, risk, symptom-driven prediction, reminders, streaks, content feed, or AI interpretation.
- No merging of Physical and Mental histories or change to existing AI review-before-save behavior.

## Acceptance criteria

1. A user can explicitly start, end, correct, and remove a past/current period; optional bleeding days remain supported.
2. No estimate appears before two starts; later estimates update after corrections and are visually/textually distinct from recorded facts.
3. A selected-day check-in can save optional domain-specific records without a third history type.
4. Whole Health shows a factual range summary and direct timing labels, while individual records preserve their source domain.
5. Physical and combined visit briefs include removable, default-on cycle timing; mental-only briefs do not add unrelated cycle content.
