# Scalable Natural-Language Guidelines Framework

**Date:** 2026-07-04  
**Status:** Draft for review  
**Scope:** Re-architect the guidelines domain to support arbitrary user-defined guidelines evaluated by AI, replacing rigid schema-specific code.

---

## 1. Context & Goal

Currently, the guidelines system has a rigid schema structure:
- `time_budget` kind: tied to specific effort categories (`deep_work`, `errand`, etc.) and period.
- `rule` kind: tied to specific scheduling violations (`no_meetings_before`, `no_meetings_after`, `protect_block`).

While this works for simple constraints, it does not scale. To add guidelines like "Sleep by 12:00 AM", "Wake up by 7:00 AM", "Limit screen time after 9:00 PM", or "Drink 3L of water", we would have to continually write custom database columns, backend validators, frontend selectors, and endpoints.

### The Goal
Transition to a **generic, natural-language guidelines framework** where users can input any guideline as a free-text string (e.g., *"Sleep by 12:00 AM"* or *"Focus on work for 4 hours a day"*), configure active days via `dow_mask`, toggle strictness (`is_hard`), and let Jarvis handle both **planning constraints** and **reality validation** using LLMs.

---

## 2. Proposed Architecture

```
┌────────────────────────────────────────────────────────┐
│                   User Interface                       │
│  - Input arbitrary text: "Sleep by 12am"               │
│  - Select Days (dow_mask), Strictness (is_hard)        │
└──────────────────────────┬─────────────────────────────┘
                           │ API POST / PATCH
                           ▼
┌────────────────────────────────────────────────────────┐
│               Guidelines Database Row                  │
│  - kind: "generic"                                     │
│  - params: { "kind": "generic", "text": "Sleep..." }   │
└──────────────────────────┬─────────────────────────────┘
                           │
             ┌─────────────┴─────────────┐
             ▼                           ▼
┌─────────────────────────┐ ┌─────────────────────────┐
│     AI Day Planner      │ │   Retrospective Check   │
│  (day_planner.py)       │ │   (compute_day.py)      │
│                         │ │                         │
│ - Feeds text as plan    │ │ - Compiles day's blocks,│
│   heuristics to LLM.    │ │   GCal, sleep, nutrition│
│                         │ │ - Feeds to Evaluator    │
│ - LLM Validator verifies│ │   LLM to check daily    │
│   plan against text.    │ │   guideline compliance. │
└─────────────────────────┘ └─────────────────────────┘
```

---

## 3. Detailed Design

### A. Data Schema Compatibility
To avoid breaking database schema migrations, we can leverage the existing JSON `params` column in the `guidelines` table. We add a new `GenericParams` Pydantic model to `schemas.py`:

```python
class GenericParams(BaseModel):
    kind: Literal["generic"] = "generic"
    text: str = Field(min_length=3, description="The natural language guideline instruction")
```

The top-level `GuidelineParams` union is extended to support `"generic"` as a valid kind:
```python
GuidelineParams = Annotated[
    TimeBudgetParams | RuleParams | GenericParams,
    Field(discriminator="kind"),
]
```

### B. AI Day Planner Generation
During plan generation (`day_planner.py`), all active guidelines for the day (whether structured or generic) are injected as simple text instructions in the prompt.
For example:
```
Guidelines to honor today:
- [HARD] Sleep by 12:00 AM.
- [soft] Focus on work for 4 hours a day.
```
The planning LLM uses these directly to schedule task blocks.

---

### C. Plan Validation & Reality Auditing

Since Python code cannot validate arbitrary rules like *"Limit screen time after 9:00 PM"*, we introduce an **AI-driven Evaluator**.

#### 1. Plan Validation (During Planning Retry Loop)
After the LLM generates a proposed plan, we validate it using a lightweight LLM call instead of (or in addition to) deterministic rules.

**Evaluator Prompt Example:**
```
Evaluate the proposed day plan against the guidelines:
Proposed Plan:
[Plan JSON]

Guidelines:
1. [HARD] Sleep by 12:00 AM

Does the plan violate any guidelines? Return JSON matching:
{
  "is_valid": false,
  "violations": [{"constraint": "hard_guideline", "detail": "Meeting scheduled at 00:30 violating 'Sleep by 12:00 AM'"}]
}
```

If the plan violates a hard guideline, the `DayPlanner` automatically retries up to 2 times, feeding back the LLM-generated violation details.

#### 2. Retrospective Reality Validation (For Dashboard & Planner View)
During `compute_day`, we fetch the compiled reality of the day: GCal events, planned blocks, actual sleep logs, nutrition logs, and focus sessions. We pass this compiled context to the AI Evaluator to calculate guideline progress:

**Retrospective Prompt Example:**
```
Evaluate this user's day:
- Sleep Log: Slept at 00:45 AM, woke at 07:15 AM
- Total Focus blocks: 240 minutes

Guidelines:
1. Sleep by 12:00 AM (Target: 00:00)
2. Focus on work for 4 hours a day

Analyze compliance and return JSON:
[
  {
    "guideline_id": "uuid-1",
    "status": "violated",
    "detail": "Actual bedtime was 00:45 AM (target 12:00 AM)"
  },
  {
    "guideline_id": "uuid-2",
    "status": "achieved",
    "detail": "Completed 4 hours of focus work"
  }
]
```

This response is serialized directly into `GuidelineProgressOut` to render instantly on the planner dashboard.

---

## 4. Frontend UX Changes

### 1. Guideline Creation Modal
- Add a new "Generic / Custom" option tab (or make it the default).
- Provide a simple text area: *"What is your guideline?"* with suggestions (e.g. "Sleep by 12:00 AM", "Work for 4 hours", "Drink 3L of water").
- Allow selecting active days (`dow_mask`) and strictness (`is_hard`).

### 2. Guideline Cards on Dashboard
- Display the natural language guideline text directly.
- Show compliance status (green checkmark for Achieved, orange warning for Violations, or gray for Unscheduled/Pending).

---

## 5. Migration Path & Backward Compatibility

- **Step 1:** Implement `GenericParams` schema on the backend. This is backward-compatible and does not require Alembic migrations.
- **Step 2:** Update `day_planner.py` to format all active guidelines as text instructions for the generator LLM.
- **Step 3:** Implement the LLM-based `validate_proposed_plan` and retrospective evaluation services. Keep the deterministic check as a fallback or baseline validator.
- **Step 4:** Enhance the React frontend to support generic text creation and display.
- **Step 5 (Optional):** Phase out legacy specific rules if the generic natural-language system handles them with high reliability.
