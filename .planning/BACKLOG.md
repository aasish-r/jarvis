# Backlog

Deferred work that is not scheduled into a fixed phase. Promoted into a milestone via
`/gsd:review-backlog` when timing makes sense.

---

## Guidelines AI prompt entry

**Captured:** 2026-05-22
**Source:** Sketch round for Phase 7 (Guidelines Domain), 2026-05-22
**Depends on:** Phase 7 (must ship manual `/guidelines` page first)

### Summary

Add free-text AI-prompt entry to the `/guidelines` page and the create-guideline modal.
User types a natural-language guideline (e.g. *"4h deep work weekdays, protect 12:30–13:30
for lunch, no meetings after 5pm"*) → Jarvis extracts N pending guidelines → user
confirms / edits / discards each one in a `pending review` preview card.

### Why this is backlog, not Phase 7

CONTEXT.md decision **D-17** for Phase 7 explicitly excludes AI / LLM dependency. The
locked phase scope is user-declared guidelines only. This capability was deferred during
the same context-gathering session (CONTEXT.md `<deferred>` section: *"AI extraction of
Guidelines from journal/Telegram text … future capability, plug into
`app/ai/extraction.py` triage layer"*).

The sketch round on 2026-05-22 surfaced strong design preference for AI prompt as the
**primary** entry surface. To honor the locked Phase 7 scope without losing the design
direction, the AI work is pulled into this backlog with the canonical design preserved
in sketches 001-D and 003-D.

### Canonical design (already validated)

- `.planning/sketches/001-guidelines-page-layout/index.html` — Variant D (resting / thinking / extracted-preview / empty states)
- `.planning/sketches/003-guideline-modal/index.html` — Variant D (AI prompt mode + manual disclosure)
- `.planning/sketches/MANIFEST.md` — winners table (target column = D)

The sketches use real Jarvis Tailwind tokens; no re-sketch required when this is promoted.

### Implementation hints (high-level only — discuss-phase will refine)

- **AI extraction service:** `app/ai/extraction.py` already has the triage → fan-out pattern. Add a `guidelines` extractor that returns a list of `time_budget` + `rule` records keyed off the discriminated-union schema from Phase 7's `app/domains/guidelines/schemas.py`.
- **Status flow:** AI-created records start as `status: pending_review` (per CLAUDE.md); user confirm flips to `status: active`. Discard archives.
- **Audit:** every extraction call writes to `ai_audit_logs` (existing pattern).
- **API:** new endpoint, e.g. `POST /api/guidelines/extract` → `{ prompt: string }` returns `[Guideline]` in pending state. Confirmation reuses existing PATCH `/api/guidelines/{id}` to flip status.
- **Frontend:** new `<AIPromptBlock />` component used in two places (page header + modal default mode). Reuses pending-review card pattern from `frontend/src/components/PendingMealCard.tsx` (closest analog).

### Out of scope for this item

- Auto-extraction of guidelines from journal entries / Telegram messages (a separate, larger backlog item if the team wants it)
- Adherence metrics / weekly summary integration (already in Phase 11+ scope)

### Promotion checklist

- [ ] Phase 7 shipped + verified
- [ ] Confirm AI extraction is still the right next-step (vs other backlog)
- [ ] Run `/gsd:discuss-phase` for the new phase number to lock decisions
- [ ] Sketches 001-D and 003-D auto-load via the `sketch-findings-jarvis` skill — verify before planning
