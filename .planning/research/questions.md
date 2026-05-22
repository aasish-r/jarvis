# Open Research Questions

Open factual questions that surfaced during planning sessions but weren't resolved. Each entry has a trigger condition for when to investigate.

---

## Q1 — How prescriptive can AI safely be on overwhelm/slippage detection without false-positives that nag on hard-life days?

**Captured:** 2026-05-21 from /gsd:explore session about Focus & Flow page.

**Why it matters:** The Focus page v1 has a Suggest mode that proposes one specific change ("schedule a morning walk tomorrow") when overwhelm or slippage is detected. The failure mode is false-positives — the page tells you you're failing on a day you fought with your spouse or were ill. The user explicitly said "if health is not good or a fight with spouse comes up that should be ok" — the system must respect that.

**Mitigation already in concept:** Journal extraction infers slippage *reasons* from prose. Days with contextually-explained slippage are treated softly. But this only works *if* the user wrote a journal entry that mentioned the cause.

**What's still unresolved:**

1. What's the threshold of evidence before AI suggests an intervention? (1 missed P1? Pattern across 3 days? Statistical anomaly vs personal baseline?)
2. How does AI behave on cold days — when journal has no entry yet, slippage data is incomplete, but the page is opened? Does it stay silent? Show generic data without interpretation?
3. Are there published patterns in "considerate AI coaching" or "non-toxic gamification" research that prescribe answers here?
4. Can we test this safely without shipping? E.g., have AI run silently for N days writing what it *would* have suggested, then user reviews retrospectively?

**When to investigate:** Before Phase 3 of the Focus & Flow milestone (the AI-narrative phase). Not in the planner milestone — irrelevant there.

**Suggested approach:** /gsd:phase-researcher with this question, plus probably some specific framing keywords for literature search ("non-toxic productivity AI", "considerate coaching agents", "behavioral nudge calibration").
