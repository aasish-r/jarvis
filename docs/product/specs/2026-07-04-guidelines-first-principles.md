# Guidelines from First Principles: Coaching Contracts (Simplified)

**Date:** 2026-07-04  
**Status:** Proposal for review  
**Scope:** Re-architect guidelines into a unified, natural-language coaching contract and AI-driven validation engine, omitting conditional triggers and day-of-week complexities for now.

---

## 1. Deconstructing the Problem (First Principles)

### What is a guideline in an AI Life Coach?
A guideline is a **behavioral preference or boundary** declared by the user to shape their lifestyle and scheduling.

### Why do they exist?
To close the gap between **intention** (what the user wants to do) and **action** (what the user actually does). 

### How are they currently handled?
The system splits guidelines into specific categories (`time_budget`, `no_meetings_before`, etc.) and enforces them with hardcoded Python validation.

### Why does this fail?
1. **Rule Bloat:** Every new rule requires database, schema, backend, validation, and UI additions.
2. **Binary Checking:** Code checks rules in a binary pass/fail way (e.g. *"Meeting scheduled at 00:05 = Fail"*). An AI coach should understand the *context* and *intent* of natural guidelines (e.g., *"You scheduled work late because your afternoon was fully booked with meetings"*).

---

## 2. The New Paradigm: "Coaching Contracts"

Instead of rigid scheduling checks, we re-imagine guidelines as a list of **Coaching Contracts** between the user and Jarvis. 

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           Coaching Contract                             │
│                                                                         │
│  Statement: "Sleep by 12:00 AM"                                         │
│  Strictness: Hard Boundary vs. Soft Target                              │
└────────────────────────────────────┬────────────────────────────────────┘
                                     │
                    ┌────────────────┴────────────────┐
                    ▼                                 ▼
       ┌────────────────────────┐         ┌────────────────────────┐
       │   Planning Constraints │         │  Reality Gap Auditing  │
       │                        │         │                        │
       │   Planner LLM uses     │         │   Evaluator LLM compares│
       │   contracts to shape   │         │   actual day logs with │
       │   the daily schedule.  │         │   contracts for feedback.│
       └────────────────────────┘         └────────────────────────┘
```

### A. The Schema: Simple, Unified, Text-Based
We store generic guidelines using the existing database schema without migrations by utilizing the JSON `params` column:

- `kind`: `"generic"`
- `is_hard`: Boolean (Hard boundary vs. soft target)
- `status`: `"active"` | `"archived"`
- `params`: `{ "kind": "generic", "text": "Focus on work for 4 hours a day" }`

---

## 3. How Evaluation Works: "Reality Gap Analysis"

Evaluation shifts from deterministic parsing to semantic LLM evaluation. The system evaluates guidelines at two checkpoints:

### Checkpoint 1: Pre-Facto (AI Planner Generation)
During day planning, active contracts are fed directly into the planner system prompt:
```
Active coaching contracts to honor today:
- [HARD] Sleep by 12:00 AM
- [soft] Focus on work for 4 hours
```
The AI Planner respects these instructions while placing task blocks.

---

### Checkpoint 2: Post-Facto (The Reality Gap Audit)
Instead of individual programmatic validations, the daily audit uses a single **Reality Gap Engine**. At the end of each day (or when compiling the planner view), Jarvis compiles the day's timeline:

```json
{
  "schedule": ["09:00 - 10:30 Focus Session", "15:00 - 16:30 Meeting"],
  "gcal": ["13:00 - 14:30 Product Alignment"],
  "logs": {
    "sleep": {"bed_time": "00:30", "wake_time": "07:15", "quality": 4},
    "wellbeing": {"lost_minutes": 45, "opens": 15}
  }
}
```

The system sends this timeline and the list of active contracts to a lightweight LLM Evaluator.

#### Prompt:
```
You are Jarvis's Auditing Engine. Compare the user's actual day logs against their Coaching Contracts.
Contracts:
1. [HARD] Sleep by 12:00 AM (target 00:00)
2. [soft] Focus on work for 4 hours (target 240m)

Identify compliance and return JSON:
[
  {
    "contract_id": "uuid-1",
    "status": "violated",
    "detail": "Bedtime was 00:30 (target 12:00 AM)",
    "reasoning": "You scheduled your evening focus block late because your afternoon was fully booked with meetings."
  },
  {
    "contract_id": "uuid-2",
    "status": "achieved",
    "detail": "Completed 4 hours of focus work",
    "reasoning": "You hit your deep work blocks successfully in the morning."
  }
]
```

---

## 4. Key Advantages of the First-Principles Approach

1. **Infinite Scaling:** Users can define *any* guideline: nutrition limits, water targets, workout frequency, screen time caps, or focus targets. The LLM evaluator adapts immediately without new code.
2. **Contextual Reasoning:** Instead of a dry "Violated" warning banner, the UI can show the **reasoning** (e.g. *"You slept late because your afternoon meetings pushed your focus block into the night"*). This turns constraints into actual coaching.
3. **No Alembic migrations:** The entire rule definition is stored in a clean text string, eliminating complex JSON structures.
