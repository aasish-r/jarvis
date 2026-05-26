---
sketch: 002
name: guideline-card
question: "How do dow chips, soft/hard pill, kind summary, and overflow menu fit on one card?"
winner: "A"
tags: [card, component]
---

# Sketch 002: Guideline card

## Design Question

CONTEXT.md D-12 says each card shows: title, summary, dow_mask chips, soft/hard pill,
overflow menu. That's a lot. This sketch tests three densities.

D-08 says soft/hard is a click-to-toggle inline pill — every variant honors that and
the pill is wired (try clicking it). Hard guidelines also get a 3px accent-red left
border for at-a-glance status.

## How to View

    open .planning/sketches/002-guideline-card/index.html

Click any **soft / hard pill** to flip it — it triggers the left-border accent on
hard. Click any **dow chip** to toggle that day on/off (real interaction from D-13).

## Variants

- **A: Chips on side** — Title + summary block, then dow chips + pill clustered on the right edge, then overflow menu. Most compact. Two-line card. Risk: chips compete with title for horizontal space on narrow viewports or with longer titles.
- **B: Chips on bottom** — Title and overflow menu on the top row; summary line; thin divider; meta row at the bottom (chips + dow shortcut label on the left, pill on the right). Taller card; clearest hierarchy; best when you want the meta to feel like *secondary info*. Adds a subtle "Weekdays / Every day / Weekends" text label next to the chips.
- **C: Single line** — Each guideline is a one-line row with kind icon, expressive title using bold for the load-bearing value (4h, 5h, before 10:00), then chips + pill + overflow. Densest. Trade-off: the secondary "summary" copy disappears (revealed via overflow menu or hover). Best for users with lots of guidelines.

## What to Look For

- **Title legibility** — does "Deep work — 4h / day" read clearly in each variant, or does the chip cluster pull your eye away?
- **Soft vs hard signaling** — the pill is the explicit signal; the 3px left border is the ambient signal. Does the border feel like the right amount of warning, or too loud / too quiet? Try toggling.
- **dow chip readability** — at this size (16px chips), can you actually parse the active days, or is it pure decoration?
- **Where the overflow menu lives** — far-right corner (A, C) feels conventional but adds horizontal pressure; top-right (B) feels intentional but disconnects from the metadata.
- **Scaling** — what does each variant feel like with 8+ cards stacked? B's taller cards add scrolling cost; C's density rewards you most.
- **dow shortcut label (B only)** — does "Weekdays" / "Every day" next to the chips help, or duplicate them? Worth keeping?

## Winner: Variant A — chips on side

**Why it won:** Compact two-line card. Chips + pill cluster on the right edge keep the title block clean and consistent across both kinds. Hard guidelines get a 3px `accent-red` left border for ambient at-a-glance status.

**Encoded for the executor:**
- Card padding: `16px` (matches `.card` token)
- Title: `text-sm font-medium text-text-primary`
- Summary: `text-xs text-text-muted` (one line)
- Right cluster gap: `8px`; chips first, then pill, then `⋯` overflow
- `.is-hard`: `border-left: 3px solid var(--color-accent-red)`
- Pill click → optimistic toggle `is_hard`, PATCH `/api/guidelines/{id}` (D-08)
