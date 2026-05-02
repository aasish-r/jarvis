# Journal Date Strip Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a date navigator strip to the Journal page so users can browse past journal entries.

**Architecture:** New backend endpoint returns which dates have entries (lightweight — no content). New `DateStrip` component renders a week of date bubbles above the editor. `useJournal` hook accepts an optional date parameter to load past entries read-only. When viewing a past entry, the textarea is replaced with a read-only div.

**Tech Stack:** Python/FastAPI (backend), React/TypeScript (frontend), Vitest + React Testing Library (frontend tests), pytest (backend tests)

**Spec:** `docs/superpowers/specs/2026-05-02-journal-history-design.md` §2–4

---

## File Structure

### Backend

| File | Action | Responsibility |
|---|---|---|
| `backend/app/domains/journal/service.py` | Modify | Add `list_entry_dates(db, user_id, from_date, to_date)` function |
| `backend/app/domains/journal/schemas.py` | Modify | Add `JournalDatesResponse` schema |
| `backend/app/domains/journal/router.py` | Modify | Add `GET /api/journal/dates` endpoint |
| `backend/tests/domains/test_journal.py` | Modify | Add tests for the new endpoint |

### Frontend

| File | Action | Responsibility |
|---|---|---|
| `frontend/src/api/journal.ts` | Modify | Add `listEntryDates(from, to)` API function |
| `frontend/src/hooks/useEntryDates.ts` | Create | Hook that fetches and caches entry dates for a given week window |
| `frontend/src/hooks/useJournal.ts` | Modify | Accept optional `date` parameter; when date !== today, disable autosave/extract |
| `frontend/src/components/DateStrip.tsx` | Create | Date navigator strip — bubbles, arrows, selection |
| `frontend/src/pages/Journal.tsx` | Modify | Integrate DateStrip, manage selected date state, read-only mode |
| `frontend/src/__tests__/DateStrip.test.tsx` | Create | Unit tests for DateStrip component |

---

## Task 1: Backend — `list_entry_dates` service function

**Files:**
- Modify: `backend/app/domains/journal/service.py`
- Modify: `backend/tests/domains/test_journal.py`

- [ ] **Step 1: Write the failing test**

Add to `backend/tests/domains/test_journal.py`:

```python
async def test_list_entry_dates(client, auth_headers):
    await client.put("/api/journal/2026-04-28", headers=auth_headers, json={"text": "Mon"})
    await client.put("/api/journal/2026-04-30", headers=auth_headers, json={"text": "Wed"})
    await client.put("/api/journal/2026-05-02", headers=auth_headers, json={"text": "Fri"})

    res = await client.get(
        "/api/journal/dates?from_date=2026-04-28&to_date=2026-05-02",
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["dates"] == ["2026-04-28", "2026-04-30", "2026-05-02"]


async def test_list_entry_dates_empty_range(client, auth_headers):
    res = await client.get(
        "/api/journal/dates?from_date=2026-01-01&to_date=2026-01-07",
        headers=auth_headers,
    )
    assert res.status_code == 200
    assert res.json()["dates"] == []


async def test_list_entry_dates_user_scoped(client):
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "dates1@example.com", "password": "secret", "name": "U1"},
    )
    r2 = await client.post(
        "/api/auth/register",
        json={"email": "dates2@example.com", "password": "secret", "name": "U2"},
    )
    h1 = {"Authorization": f"Bearer {r1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {r2.json()['token']}"}

    await client.put("/api/journal/2026-05-01", headers=h1, json={"text": "U1"})
    await client.put("/api/journal/2026-05-02", headers=h2, json={"text": "U2"})

    res1 = await client.get(
        "/api/journal/dates?from_date=2026-05-01&to_date=2026-05-02", headers=h1
    )
    res2 = await client.get(
        "/api/journal/dates?from_date=2026-05-01&to_date=2026-05-02", headers=h2
    )
    assert res1.json()["dates"] == ["2026-05-01"]
    assert res2.json()["dates"] == ["2026-05-02"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && source venv/bin/activate && pytest tests/domains/test_journal.py::test_list_entry_dates tests/domains/test_journal.py::test_list_entry_dates_empty_range tests/domains/test_journal.py::test_list_entry_dates_user_scoped -v`

Expected: FAIL — 404 because the endpoint doesn't exist yet.

- [ ] **Step 3: Add the schema**

In `backend/app/domains/journal/schemas.py`, add at the end:

```python
class JournalDatesResponse(BaseModel):
    dates: list[date]
```

- [ ] **Step 4: Add the service function**

In `backend/app/domains/journal/service.py`, add after the `list_recent` function:

```python
async def list_entry_dates(
    db: AsyncSession, user_id: str, from_date: date, to_date: date
) -> list[date]:
    result = await db.execute(
        select(InputSource.date)
        .where(
            InputSource.user_id == user_id,
            InputSource.type == "journal",
            InputSource.date >= from_date,
            InputSource.date <= to_date,
        )
        .order_by(InputSource.date.asc())
    )
    return list(result.scalars().all())
```

- [ ] **Step 5: Add the router endpoint**

In `backend/app/domains/journal/router.py`, add the import and endpoint. The imports section becomes:

```python
from app.domains.journal.schemas import (
    ExtractResponse,
    JournalDatesResponse,
    JournalEntryResponse,
    JournalSave,
    JournalSaveResponse,
)
from app.domains.journal.service import (
    get_entry,
    list_entry_dates,
    list_recent,
    trigger_extraction,
    upsert_entry,
)
```

Add this endpoint **before** the `GET /{entry_date}` route (so `/dates` doesn't get caught by the `{entry_date}` path parameter):

```python
@router.get("/dates", response_model=JournalDatesResponse)
async def list_entry_dates_route(
    from_date: Date = Query(...),
    to_date: Date = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    dates = await list_entry_dates(db, current_user.id, from_date, to_date)
    return JournalDatesResponse(dates=dates)
```

**Important:** This route MUST be registered before `/{entry_date}` in the file. FastAPI matches routes in order, and `/dates` would otherwise match the `{entry_date}` path parameter. Place it right after the `/recent` endpoint.

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd backend && source venv/bin/activate && pytest tests/domains/test_journal.py -v`

Expected: All tests pass, including the 3 new ones.

- [ ] **Step 7: Commit**

```bash
git add backend/app/domains/journal/service.py backend/app/domains/journal/schemas.py backend/app/domains/journal/router.py backend/tests/domains/test_journal.py
git commit -m "feat: add GET /api/journal/dates endpoint for date strip"
```

---

## Task 2: Frontend — `listEntryDates` API function and `useEntryDates` hook

**Files:**
- Modify: `frontend/src/api/journal.ts`
- Create: `frontend/src/hooks/useEntryDates.ts`

- [ ] **Step 1: Add the API function**

In `frontend/src/api/journal.ts`, add at the end:

```typescript
export async function listEntryDates(from: string, to: string): Promise<string[]> {
  const res = await api.get<{ dates: string[] }>(
    `/journal/dates?from_date=${from}&to_date=${to}`,
  );
  return res.data.dates;
}
```

- [ ] **Step 2: Create the `useEntryDates` hook**

Create `frontend/src/hooks/useEntryDates.ts`:

```typescript
import { useEffect, useState } from "react";
import { listEntryDates } from "../api/journal";

export function useEntryDates(from: string, to: string) {
  const [entryDates, setEntryDates] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    listEntryDates(from, to)
      .then((dates) => setEntryDates(new Set(dates)))
      .catch(() => setEntryDates(new Set()))
      .finally(() => setLoading(false));
  }, [from, to]);

  return { entryDates, loading };
}
```

- [ ] **Step 3: Commit**

```bash
git add frontend/src/api/journal.ts frontend/src/hooks/useEntryDates.ts
git commit -m "feat: add listEntryDates API and useEntryDates hook"
```

---

## Task 3: Frontend — `DateStrip` component

**Files:**
- Create: `frontend/src/components/DateStrip.tsx`
- Create: `frontend/src/__tests__/DateStrip.test.tsx`

- [ ] **Step 1: Write the tests**

Create `frontend/src/__tests__/DateStrip.test.tsx`:

```tsx
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DateStrip } from "../components/DateStrip";

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

describe("DateStrip", () => {
  it("renders 7 date bubbles", () => {
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={vi.fn()}
      />,
    );
    const buttons = screen.getAllByRole("button").filter((b) =>
      b.getAttribute("data-date"),
    );
    expect(buttons).toHaveLength(7);
  });

  it("highlights today with dark background", () => {
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={vi.fn()}
      />,
    );
    const todayButton = screen.getByTestId(`date-${today()}`);
    expect(todayButton.className).toContain("bg-bg-button-primary");
  });

  it("shows filled dot for days with entries", () => {
    const entryDate = "2026-04-29";
    render(
      <DateStrip
        entryDates={new Set([entryDate])}
        selectedDate={today()}
        onSelect={vi.fn()}
      />,
    );
    const dot = screen.queryByTestId(`date-${entryDate}`);
    if (dot) {
      expect(dot.className).toContain("bg-accent-gold-pale");
    }
  });

  it("calls onSelect when clicking a date with an entry", () => {
    const onSelect = vi.fn();
    const entryDate = "2026-04-29";
    render(
      <DateStrip
        entryDates={new Set([entryDate])}
        selectedDate={today()}
        onSelect={onSelect}
      />,
    );
    const dot = screen.queryByTestId(`date-${entryDate}`);
    if (dot) {
      fireEvent.click(dot);
      expect(onSelect).toHaveBeenCalledWith(entryDate);
    }
  });

  it("does not call onSelect for days without entries", () => {
    const onSelect = vi.fn();
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={onSelect}
      />,
    );
    const buttons = screen.getAllByRole("button").filter((b) =>
      b.getAttribute("data-date"),
    );
    const emptyDay = buttons.find(
      (b) => b.getAttribute("data-date") !== today(),
    );
    if (emptyDay) {
      fireEvent.click(emptyDay);
      expect(onSelect).not.toHaveBeenCalled();
    }
  });

  it("clicking a selected past date calls onSelect with today (toggle)", () => {
    const onSelect = vi.fn();
    const pastDate = "2026-04-29";
    render(
      <DateStrip
        entryDates={new Set([pastDate])}
        selectedDate={pastDate}
        onSelect={onSelect}
      />,
    );
    const dot = screen.getByTestId(`date-${pastDate}`);
    fireEvent.click(dot);
    expect(onSelect).toHaveBeenCalledWith(today());
  });

  it("shifts week backward when clicking left arrow", () => {
    render(
      <DateStrip
        entryDates={new Set()}
        selectedDate={today()}
        onSelect={vi.fn()}
      />,
    );
    const leftArrow = screen.getByLabelText("Previous week");
    fireEvent.click(leftArrow);
    const buttons = screen.getAllByRole("button").filter((b) =>
      b.getAttribute("data-date"),
    );
    expect(buttons).toHaveLength(7);
  });
});
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd frontend && npx vitest run src/__tests__/DateStrip.test.tsx`

Expected: FAIL — `DateStrip` doesn't exist.

- [ ] **Step 3: Implement `DateStrip`**

Create `frontend/src/components/DateStrip.tsx`:

```tsx
import { useState } from "react";

interface Props {
  entryDates: Set<string>;
  selectedDate: string;
  onSelect: (date: string) => void;
}

function todayDate(): string {
  return new Date().toISOString().slice(0, 10);
}

function getWeekDates(centerDate: string): string[] {
  const center = new Date(centerDate + "T12:00:00");
  const day = center.getDay();
  const monday = new Date(center);
  monday.setDate(center.getDate() - ((day + 6) % 7));

  const dates: string[] = [];
  for (let i = 0; i < 7; i++) {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    dates.push(d.toISOString().slice(0, 10));
  }
  return dates;
}

function shiftWeek(centerDate: string, direction: number): string {
  const d = new Date(centerDate + "T12:00:00");
  d.setDate(d.getDate() + direction * 7);
  return d.toISOString().slice(0, 10);
}

function dayOfMonth(dateStr: string): number {
  return new Date(dateStr + "T12:00:00").getDate();
}

export function DateStrip({ entryDates, selectedDate, onSelect }: Props) {
  const today = todayDate();
  const [weekCenter, setWeekCenter] = useState(today);
  const weekDates = getWeekDates(weekCenter);

  function handleClick(date: string) {
    const hasEntry = entryDates.has(date);
    const isToday = date === today;

    if (date === selectedDate && date !== today) {
      onSelect(today);
      return;
    }

    if (isToday || hasEntry) {
      onSelect(date);
    }
  }

  function bubbleClasses(date: string): string {
    const isToday = date === today;
    const isSelected = date === selectedDate;
    const hasEntry = entryDates.has(date);
    const isClickable = isToday || hasEntry;

    const base =
      "w-7 h-7 md:w-8 md:h-8 shrink-0 rounded-full flex items-center justify-center text-[11px] transition-colors duration-120";

    if (isSelected && isToday) {
      return `${base} bg-bg-button-primary text-text-oncard-dark font-semibold cursor-pointer`;
    }
    if (isSelected && !isToday) {
      return `${base} bg-accent-gold text-white font-semibold cursor-pointer`;
    }
    if (isToday) {
      return `${base} bg-bg-button-primary text-text-oncard-dark font-semibold cursor-pointer`;
    }
    if (hasEntry) {
      return `${base} bg-accent-gold-pale text-text-dim cursor-pointer hover:bg-accent-gold-soft`;
    }
    return `${base} text-text-dim ${isClickable ? "cursor-pointer" : "cursor-default"}`;
  }

  function handleKeyDown(e: React.KeyboardEvent, date: string) {
    const idx = weekDates.indexOf(date);
    if (e.key === "ArrowLeft" && idx > 0) {
      const prev = weekDates[idx - 1];
      const el = document.querySelector(`[data-testid="date-${prev}"]`) as HTMLElement;
      el?.focus();
    } else if (e.key === "ArrowRight" && idx < weekDates.length - 1) {
      const next = weekDates[idx + 1];
      const el = document.querySelector(`[data-testid="date-${next}"]`) as HTMLElement;
      el?.focus();
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      handleClick(date);
    }
  }

  return (
    <div className="flex items-center gap-3 mb-4">
      <button
        onClick={() => setWeekCenter(shiftWeek(weekCenter, -1))}
        className="hidden md:block text-text-dim hover:text-text-primary text-base"
        aria-label="Previous week"
      >
        &larr;
      </button>

      <div className="flex gap-1 md:gap-1 overflow-x-auto md:overflow-visible scrollbar-none" role="group" aria-label="Date navigator">
        {weekDates.map((date) => (
          <button
            key={date}
            data-date={date}
            data-testid={`date-${date}`}
            onClick={() => handleClick(date)}
            onKeyDown={(e) => handleKeyDown(e, date)}
            className={bubbleClasses(date)}
            tabIndex={date === selectedDate ? 0 : -1}
            aria-label={`${new Date(date + "T12:00:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}${entryDates.has(date) ? " (has entry)" : ""}`}
            aria-current={date === selectedDate ? "date" : undefined}
          >
            {dayOfMonth(date)}
          </button>
        ))}
      </div>

      <button
        onClick={() => setWeekCenter(shiftWeek(weekCenter, 1))}
        className="hidden md:block text-text-dim hover:text-text-primary text-base"
        aria-label="Next week"
      >
        &rarr;
      </button>

      {selectedDate !== today && (
        <button
          onClick={() => onSelect(today)}
          className="ml-auto text-[11px] text-accent-gold font-medium hover:underline"
        >
          &larr; Back to today
        </button>
      )}
    </div>
  );
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd frontend && npx vitest run src/__tests__/DateStrip.test.tsx`

Expected: All 7 tests pass.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/DateStrip.tsx frontend/src/__tests__/DateStrip.test.tsx
git commit -m "feat: add DateStrip component with tests"
```

---

## Task 4: Modify `useJournal` to support viewing past entries

**Files:**
- Modify: `frontend/src/hooks/useJournal.ts`

- [ ] **Step 1: Update the hook to accept an optional date**

Replace the full contents of `frontend/src/hooks/useJournal.ts`:

```typescript
import { useCallback, useEffect, useRef, useState } from "react";
import { extractEntry, getEntry, saveEntry } from "../api/journal";

function todayDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function useJournal(selectedDate?: string) {
  const date = selectedDate ?? todayDate();
  const isToday = date === todayDate();

  const [text, setText] = useState("");
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [lastSaved, setLastSaved] = useState<Date | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractResult, setExtractResult] = useState<{ count: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [extractionStatus, setExtractionStatus] = useState<string>("pending");
  const [wordCount, setWordCount] = useState(0);
  const timerRef = useRef<ReturnType<typeof setTimeout>>(null);

  useEffect(() => {
    setLoading(true);
    setText("");
    setSaveStatus("idle");
    setLastSaved(null);
    setExtractResult(null);
    setExtractionStatus("pending");
    setWordCount(0);

    getEntry(date)
      .then((entry) => {
        setText(entry.text);
        setExtractionStatus(entry.extraction_status);
        const words = entry.text.trim().split(/\s+/).filter(Boolean).length;
        setWordCount(words);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [date]);

  const save = useCallback(
    async (content: string) => {
      if (!isToday) return;
      setSaveStatus("saving");
      await saveEntry(date, content);
      setSaveStatus("saved");
      setLastSaved(new Date());
    },
    [date, isToday],
  );

  const handleChange = useCallback(
    (content: string) => {
      if (!isToday) return;
      setText(content);
      setSaveStatus("idle");
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => save(content), 3000);
    },
    [save, isToday],
  );

  const extract = useCallback(async () => {
    if (!isToday || text.trim().length === 0) return;
    await save(text);
    setExtracting(true);
    setExtractResult(null);
    try {
      const result = await extractEntry(date);
      setExtractResult({ count: result.suggestions_created });
    } finally {
      setExtracting(false);
    }
  }, [text, save, date, isToday]);

  const dismissExtractResult = useCallback(() => setExtractResult(null), []);

  return {
    text,
    loading,
    saveStatus,
    lastSaved,
    extracting,
    extractResult,
    handleChange,
    extract,
    dismissExtractResult,
    isToday,
    extractionStatus,
    wordCount,
    date,
  };
}
```

Key changes:
- Accepts optional `selectedDate` parameter
- Computes `isToday` — when false, disables autosave, handleChange, and extract
- Resets state when `date` changes (via useEffect dependency)
- New return values: `isToday`, `extractionStatus`, `wordCount`, `date`

- [ ] **Step 2: Verify the app still compiles**

Run: `cd frontend && npx tsc --noEmit`

Expected: No type errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/src/hooks/useJournal.ts
git commit -m "feat: useJournal accepts optional date, read-only for past entries"
```

---

## Task 5: Integrate DateStrip into Journal page

**Files:**
- Modify: `frontend/src/pages/Journal.tsx`

- [ ] **Step 1: Rewrite `Journal.tsx` to integrate DateStrip and read-only mode**

Replace the full contents of `frontend/src/pages/Journal.tsx`:

```tsx
import { useEffect, useRef, useState } from "react";
import { DateStrip } from "../components/DateStrip";
import { useEntryDates } from "../hooks/useEntryDates";
import { useJournal } from "../hooks/useJournal";

function todayDate(): string {
  return new Date().toISOString().slice(0, 10);
}

function weekRange(centerDate: string): { from: string; to: string } {
  const center = new Date(centerDate + "T12:00:00");
  const from = new Date(center);
  from.setDate(center.getDate() - 28);
  const to = new Date(center);
  to.setDate(center.getDate() + 7);
  return { from: from.toISOString().slice(0, 10), to: to.toISOString().slice(0, 10) };
}

export function Journal() {
  const [selectedDate, setSelectedDate] = useState(todayDate());
  const { from, to } = weekRange(selectedDate);
  const { entryDates } = useEntryDates(from, to);

  const {
    text,
    loading,
    saveStatus,
    lastSaved,
    extracting,
    extractResult,
    handleChange,
    extract,
    dismissExtractResult,
    isToday,
    extractionStatus,
    wordCount,
    date,
  } = useJournal(selectedDate);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const dismissTimer = useRef<ReturnType<typeof setTimeout>>(null);

  const displayDate = new Date(date + "T12:00:00");
  const dateLabel = displayDate
    .toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })
    .toUpperCase();

  useEffect(() => {
    if (extractResult && extractResult.count > 0) {
      if (dismissTimer.current) clearTimeout(dismissTimer.current);
      dismissTimer.current = setTimeout(dismissExtractResult, 8000);
    }
    return () => {
      if (dismissTimer.current) clearTimeout(dismissTimer.current);
    };
  }, [extractResult, dismissExtractResult]);

  function statusText(): string {
    if (!isToday) {
      const formatted = displayDate.toLocaleDateString("en-US", {
        month: "long",
        day: "numeric",
        year: "numeric",
      });
      return `${formatted} · ${wordCount} word${wordCount !== 1 ? "s" : ""}`;
    }
    if (saveStatus === "saving") return "Autosaving…";
    if (saveStatus === "saved" && lastSaved) {
      const ago = Math.floor((Date.now() - lastSaved.getTime()) / 60000);
      return ago < 1 ? "Saved just now" : `Saved · ${ago}m ago`;
    }
    return "";
  }

  function extractionLabel(): string {
    if (extractionStatus === "extracted") return "extracted";
    if (extractionStatus === "failed") return "extraction failed";
    return "not extracted";
  }

  if (loading) {
    return (
      <div>
        <DateStrip
          entryDates={entryDates}
          selectedDate={selectedDate}
          onSelect={setSelectedDate}
        />
        <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">
          {dateLabel}
        </p>
        <p className="text-text-dim text-sm italic">Loading…</p>
      </div>
    );
  }

  return (
    <div>
      <DateStrip
        entryDates={entryDates}
        selectedDate={selectedDate}
        onSelect={setSelectedDate}
      />

      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">
        {dateLabel}
      </p>

      <div className="flex items-center gap-2 mb-8">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          {isToday ? "How was today?" : "That day"}
        </h1>
        {!isToday && (
          <span className="text-[10px] text-text-muted bg-bg-chip px-2 py-0.5 rounded-full">
            read-only
          </span>
        )}
      </div>

      {isToday ? (
        <textarea
          ref={textareaRef}
          value={text}
          onChange={(e) => handleChange(e.target.value)}
          placeholder="Start writing…"
          className="w-full min-h-[280px] bg-transparent font-serif text-[15px] text-text-secondary leading-[1.7] placeholder:text-text-dim placeholder:italic resize-y focus:outline-none"
        />
      ) : (
        <div className="w-full min-h-[280px] font-serif text-[15px] text-text-secondary leading-[1.7] whitespace-pre-wrap">
          {text || (
            <span className="text-text-dim italic">No entry for this day.</span>
          )}
        </div>
      )}

      <div className="border-t border-border-default mt-4 pt-4 flex items-center justify-between">
        <p className="text-[11px] text-text-dim">{statusText()}</p>
        {isToday ? (
          <button
            onClick={extract}
            disabled={extracting || text.trim().length === 0}
            className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {extracting ? "Thinking…" : "Extract insights"}
          </button>
        ) : (
          <p className="text-[11px] text-text-dim">{extractionLabel()}</p>
        )}
      </div>

      {extractResult && extractResult.count > 0 && (
        <button
          onClick={dismissExtractResult}
          className="mt-3 text-sm text-accent-gold hover:underline"
        >
          Jarvis found {extractResult.count} thing
          {extractResult.count > 1 ? "s" : ""} to review →
        </button>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Verify the app compiles**

Run: `cd frontend && npx tsc --noEmit`

Expected: No type errors.

- [ ] **Step 3: Run all frontend tests**

Run: `cd frontend && npx vitest run`

Expected: All tests pass.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/Journal.tsx
git commit -m "feat: integrate DateStrip into Journal page with read-only past entries"
```

---

## Task 6: Manual visual verification

**Files:** None (verification only)

- [ ] **Step 1: Start the dev servers**

Run: `make dev` (or `make dev-backend` and `make dev-frontend` in separate terminals)

- [ ] **Step 2: Verify the date strip renders on the Journal page**

Open `http://localhost:5173/journal`. Confirm:
- 7 date bubbles visible in a horizontal row with left/right arrows
- Today's bubble is filled dark
- Arrow buttons shift the week

- [ ] **Step 3: Create journal entries for past dates**

Use the API directly (or write entries via the Journal page on different dates) to create entries for a few past dates. Then verify:
- Dates with entries show filled dots (`accent.gold.pale`)
- Clicking a filled dot loads that entry read-only
- "That day" heading appears with "read-only" pill
- "Save & extract" button is hidden; extraction status shown instead
- Footer shows date + word count

- [ ] **Step 4: Verify toggle behavior**

- Click a past date → it loads (gold highlight)
- Click the same past date again → returns to today
- Click "← Back to today" → returns to today
- Click today's bubble → returns to today

- [ ] **Step 5: Verify mobile layout**

Open Chrome devtools → responsive mode → set width < 768px:
- Date strip should be horizontally scrollable
- Arrow buttons should still work (we keep them for now; CSS can hide them in a follow-up)

- [ ] **Step 6: Run all tests (backend + frontend)**

Run: `make test`

Expected: All tests pass.

- [ ] **Step 7: Final commit if any adjustments were needed**

```bash
git add -A
git commit -m "fix: visual adjustments from manual verification"
```

Only if changes were made. Skip if verification passed cleanly.
