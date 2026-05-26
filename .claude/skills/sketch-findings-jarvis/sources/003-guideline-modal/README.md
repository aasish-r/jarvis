---
sketch: 003
name: guideline-modal
question: "How does one modal serve both `time_budget` and `rule` kinds without feeling glued together?"
winner: "C"
target: "D"
tags: [form, modal]
---

# Sketch 003: Create / edit modal

## Design Question

CONTEXT.md D-11 locks "modal opens kind-locked" — clicking "+ Add a budget" opens a
modal already typed to `time_budget`; the user never picks a kind inside the modal.
Variant A makes that explicit (kind tag visible, not switchable). B and C inherit the
same constraint.

The real question this sketch resolves: how do all the fields **(category /
target_minutes / period for time_budget) OR (rule_type / start_time / end_time for
rule), plus dow_mask, plus is_hard)** organize without feeling like a wall of inputs?

## How to View

    open .planning/sketches/003-guideline-modal/index.html

Each variant shows the modal in two modes (time_budget then rule, except B which
shows step 1 then step 2 of the same time_budget creation).

The dow inputs are wired:
- Click a day chip to toggle
- Click **Weekdays / Weekends / Every day** shortcuts to set the mask
- Click the **soft / hard** toggle switch to flip is_hard

## Variants

- **A: Kind-locked flat form** — everything visible at once. ~520px wide. Simple, scannable, one-screen. Risk: feels dense for the rule mode where the field set is conditional on rule_type.
- **B: Progressive disclosure** — two collapsed steps. Step 1 is the kind-specific fields (category + target + period, or rule_type + times) with a live preview of the title. Step 2 is dow + soft/hard. Cleanest small-modal, but adds a Continue→ click and the user can't see everything at once.
- **C: Split grid** — single screen, but with a left-column field-list ("What / When / Strictness") that scrolls in sync with the right-column fields. Larger modal (640px wide). Adds visual organization without adding clicks.
- **D ★ WINNER: AI primary + C split-grid as manual fallback** — Modal opens to a textarea AI prompt with example-pill suggestions ("4 hours of deep work weekdays", "no meetings before 10am"). User submits → extracted preview shows N guidelines as confirm/edit/discard rows → user confirms all or per-row. `Add manually instead` collapses the AI block into a header pill and reveals the C split-grid form for explicit field entry. One modal, two entry modes; AI is foreground.

## What to Look For

- **Is the kind clear?** Variant A's locked-kind chip; B and C don't show one — does that feel ambiguous?
- **Rule-type → conditional fields** — A shows it inline (rule_type radio → time picker that adapts label per type). Does the contextual hint paragraph below the time picker help?
- **dow input height** — 32px chips with shortcuts above. Bigger than the card view's 16px chips for tappability. Feel right?
- **Soft/hard switch placement** — bottom of the form in all three. The switch turns red when "on" because hard means "stricter." Does that color land, or does it suggest danger/error?
- **"Save and add another"** — included in Variant A. Worth keeping for power users who want to bang out 6 budgets in a row, or extra noise?
- **Step indicator (B)** — does the two-dot indicator help orientation, or feel over-engineered for a 2-step form?
- **Field list (C)** — useful navigational anchor or visual clutter for a form this short?

## Winner — split: C ships in Phase 7, D is the backlog target

**Phase 7 implementation (`winner: C`):** Single-screen split-grid form. Field-list on left ("⏱ What / 📅 When / ⚖ Strictness"), fields on right. 640px modal. Modal opens kind-locked (D-11) — `+ Add a budget` opens to ⏱ Time budget mode; `+ Add a rule` to ⛔ Rule mode. All locked decisions D-08, D-11, D-13 honored. Honors CONTEXT.md D-17.

**Encoded for the executor (Phase 7, C variant):**
- Modal width: 640px; padding 24px; radius `var(--radius-lg)`
- Field-list column: 200px wide, right-bordered with `--color-border-subtle`
- Kind tabs at top: `⏱ Time budget` / `⛔ Rule` — visible but disabled (kind locked at open time per D-11)
- Time budget fields: category select, period kind-tabs (Daily / Weekly), target number input + unit hint, dow-shortcut row (Every day / Weekdays / Weekends), 7 dow chips (32px), hard toggle switch
- Rule fields: rule-type kind-tabs (No meetings before / No meetings after / Protect block), time input(s) — labeled adaptively per type, dow row, hard toggle
- Hard toggle = `accent-red` switch with caption "AI plans that violate it will be rejected (vs warned)"

**Future target (`target: D`):** AI prompt is the modal's default mode (textarea + suggestion pills). After submit, an extracted preview shows N pending guidelines as confirm/edit/discard rows. "Add manually instead" disclosure reveals the C split-grid. Edit mode always uses C (kind-locked).

**See:** `.planning/BACKLOG.md` → entry "Guidelines AI prompt entry".
