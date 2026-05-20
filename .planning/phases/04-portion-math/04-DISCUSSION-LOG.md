# Phase 4: Portion Math — Discussion Log

**Date:** 2026-05-20
**Mode:** discuss (default)

## Areas Selected by User
- Portion row layout & default behavior
- Prompt grammar for portion phrases

## Areas NOT Selected (planner's discretion)
- When and where the scaling happens — SPEC mandates server-side scaling on persistence; planner picks the exact pipeline insertion point
- PATCH endpoint scope — `/fitness/meals/{id}` is the editor's path; planner decides whether `/api/nutrition/logs/{id}` also accepts the new fields

## Q&A Trace

### Round 1 — Area 1 (Portion row layout)

**Q: Where does the "Prepared (g) / You ate (g)" portion row appear in the editor?**
- Options: top-of-editor / bottom-near-totals / hidden-behind-toggle
- **Selected:** Top of editor, above ingredients
- Locked as: D-01

**Q: How should the editor render ingredient kcal columns when consumed_g ≠ prepared_total_g?**
- Options: scaled only / both columns / recipe values + total recomputes
- **Selected:** Show recipe values; total recomputes from portion
- Locked as: D-02

**Q: What happens for a brand-new meal with no implied portion?**
- Options: null / always 100% / null until edit
- **Selected:** "Show me how 3 will look like" → re-asked with previews
- Re-ask round: greyed-100% / hide-when-equal / empty-placeholders
- **Selected:** Hide portion row when consumed = prepared
- Locked as: D-03

### Round 2 — Area 2 (Prompt grammar)

**Q: Which phrasings should the LLM recognize as portion signals? (multiSelect)**
- Options: "had Yg of [the/this]" / "had a bowl/half/portion" / "ate Yg from a Zg bowl" / "had Yg X" with multi-ingredient
- **Selected:** First three (rejected the ambiguous fourth)
- Locked as: D-05

**Q: When uncertain between portion vs ingredient qty, what should the LLM do?**
- Options: default to ingredient / stage as low-quality / extract both
- **Selected:** Stage as low-quality / pending review (reuses existing gate)
- Locked as: D-06

**Q: Should the prompt populate prepared_total_g from text, or always leave null and let enrichment compute?**
- Options: enrichment always / LLM extracts both / LLM never sets it
- **Selected:** Enrichment always computes prepared_total_g
- Locked as: D-07
- **Tension noted:** This conflicts mildly with accepting "ate Yg from a Zg bowl" as a recognized phrase (Z is dropped in v1). Captured in deferred ideas.

## Tensions Resolved Inline

| Tension | Resolution |
|---|---|
| "ate Yg from Zg bowl" recognized but `Z` dropped | LLM still extracts `consumed_g=Y`; `Z` not preserved in v1 schema. User can edit `prepared_total_g` post-hoc. Captured in deferred ideas. |
| Q1's "scaled values" preview mismatch with Q2's "recipe values" choice | Q1 preview was showing recipe (full-bowl) kcal already; both answers consistent on read. Confirmed in D-02. |

## Deferred Ideas Captured

- Saved-meals registry + recall (entire next phase)
- User-stated bowl size in extraction (`Z` from "ate Yg from Zg bowl")
- AI auto-suggest "save this as a dish?"
- Mid-meal updates via journal grammar
- Multi-portion / split logging
- Backfill of historical logs

## Claude's Discretion

- Migration column types & ordering (nullable Float per SPEC)
- Test layout (existing patterns in `backend/tests/` and `frontend/src/__tests__/`)
- PATCH endpoint scope (planner decides which route(s) accept new fields)
- Exact pipeline insertion point for scaling (SPEC requires server-side persistence of scaled values)

---

*Phase: 04-portion-math*
*Discussion logged: 2026-05-20*
