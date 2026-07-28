# Visit Brief Default Includes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make all visit-brief Include options selected when the form opens.

**Architecture:** Reuse the three existing React state variables and change only their initial boolean values. The current checkbox event handlers retain the ability to opt out.

**Tech Stack:** React, TypeScript, Vitest, Testing Library.

## Global Constraints

Do not change the API payload, component layout, or checkbox labels.

---

### Task 1: Default visit-brief include options

**Files:**
- Modify: `frontend/src/components/VisitBriefBuilder.tsx:17-19`
- Test: `frontend/src/__tests__/components/VisitBriefBuilder.test.tsx`

**Interfaces:**
- Consumes: existing `VisitBriefCreate` booleans `include_period_overlap`, `include_interventions`, and `include_excerpts`.
- Produces: an initially checked checkbox for each corresponding option.

- [ ] **Step 1: Write the failing test**

```tsx
expect(screen.getByRole("checkbox", { name: "Include period overlap" })).toBeChecked();
expect(screen.getByRole("checkbox", { name: "Include interventions" })).toBeChecked();
expect(screen.getByRole("checkbox", { name: "Include excerpts" })).toBeChecked();
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- --run src/__tests__/components/VisitBriefBuilder.test.tsx`
Expected: FAIL because all three checkbox states are currently false.

- [ ] **Step 3: Write minimal implementation**

```tsx
const [period, setPeriod] = useState(true);
const [interventions, setInterventions] = useState(true);
const [excerpts, setExcerpts] = useState(true);
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- --run src/__tests__/components/VisitBriefBuilder.test.tsx`
Expected: PASS.

- [ ] **Step 5: Run required frontend lint**

Run: `cd frontend && npm run lint`
Expected: exit 0.
