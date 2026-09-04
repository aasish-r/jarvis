# Phase 2 Frontend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Phase 1 placeholder frontend with the full Jarvis UI design system — warm tokens, Fraunces + Inter typography, top nav with verb dropdowns, companion rail with 10 widgets, bell/suggestions, and 5 pages (Today, Journal, Goals, Progress, Weekly Summary).

**Architecture:** Tailwind v4 CSS-first theme (no JS config file — tokens live in `index.css` via `@theme`). New `AppShell` layout replaces the old `AppLayout`. Pages are route-level components that declare their rail widget defaults. The companion rail is a global component that reads user settings + page context to render widgets. Bell is a top-nav dropdown consuming the suggestions API. All data fetching uses the existing axios client at `src/api/client.ts`.

**Tech Stack:** React 19, TypeScript 6, Vite 8, Tailwind CSS v4 (`@tailwindcss/vite`), React Router v7, Axios, Vitest + React Testing Library

**Depends on:** Phase 2 backend plan (`2026-05-02-phase2-backend.md`) — specifically: settings API (Task 2), journal API (Task 3), suggestions API (Tasks 4-5), narration API (Task 9), weekly summary API (Task 10), widget APIs (Task 11). Frontend tasks can proceed with mock data / stubs while backend lands, but final integration requires the backend.

---

## File Structure

### New files

```
frontend/
├── public/
│   └── fonts/
│       ├── Fraunces[SOFT,WONK,opsz,wght].woff2
│       └── Inter[opsz,wght].woff2
├── src/
│   ├── api/
│   │   ├── client.ts                    # (existing — unchanged)
│   │   ├── settings.ts                  # GET/PATCH /api/settings
│   │   ├── journal.ts                   # PUT/GET /api/journal/:date, GET /recent
│   │   ├── suggestions.ts              # GET/PATCH/POST /api/suggestions/*
│   │   ├── narration.ts                # GET /api/narration/today
│   │   ├── goals.ts                     # (existing endpoints, typed wrapper)
│   │   ├── widgets.ts                   # GET /api/widgets/:name
│   │   └── weekly-summary.ts           # GET /api/weekly-summaries/*
│   ├── components/
│   │   ├── ProtectedRoute.tsx           # (existing — unchanged)
│   │   ├── AppShell.tsx                 # New layout: top nav + main + rail
│   │   ├── TopNav.tsx                   # 56px top nav with verb dropdowns + bell + user menu
│   │   ├── VerbDropdown.tsx             # Hover/click dropdown for nav verbs
│   │   ├── CompanionRail.tsx            # Right rail: renders widgets, manage mode
│   │   ├── RailWidget.tsx              # Single widget wrapper (label + body)
│   │   ├── RailEditMode.tsx            # "Your widgets" / "Available" edit UI
│   │   ├── BellDropdown.tsx            # Bell icon + count badge + dropdown
│   │   ├── BellCard.tsx                # Individual suggestion card in dropdown
│   │   ├── InlineEdit.tsx              # Click-to-edit text input pattern
│   │   ├── GoalCard.tsx                # Goal card for Goals page
│   │   └── CreateGoalForm.tsx          # Natural language goal creation
│   ├── widgets/
│   │   ├── registry.ts                  # Widget catalog: id, name, compatible pages, render
│   │   ├── Yesterday.tsx
│   │   ├── OpenLoops.tsx
│   │   ├── Patterns.tsx
│   │   ├── BodyToday.tsx
│   │   ├── OpenGoals.tsx
│   │   ├── Momentum.tsx
│   │   ├── Streak.tsx
│   │   ├── WeekQuestion.tsx
│   │   ├── RelatedEntry.tsx
│   │   └── JarvisMemory.tsx
│   ├── hooks/
│   │   ├── useAuth.ts                   # (existing — unchanged)
│   │   ├── useSettings.ts              # Fetch + mutate user settings
│   │   ├── useSuggestions.ts           # Fetch pending suggestions + count
│   │   ├── useJournal.ts              # Autosave + extract for journal
│   │   ├── useNarration.ts            # Fetch today's narration
│   │   └── useRailWidgets.ts          # Compute visible widgets for current page
│   ├── pages/
│   │   ├── Today.tsx                    # Replaces Dashboard.tsx
│   │   ├── Journal.tsx                  # Full rewrite
│   │   ├── Goals.tsx                    # Full rewrite
│   │   ├── Progress.tsx                 # New page
│   │   ├── WeeklySummary.tsx           # New page
│   │   ├── Login.tsx                    # (existing — restyle only)
│   │   └── Register.tsx                 # (existing — restyle only)
│   ├── lib/
│   │   └── pages.ts                     # PageId type, page metadata, default rail widgets
│   ├── types/
│   │   └── api.ts                       # Shared API response types
│   └── App.tsx                          # Updated routes + new AppShell
```

### Modified files

```
frontend/index.html                      # Title → "Jarvis", font preload links
frontend/src/index.css                   # Full Tailwind v4 @theme with design tokens
frontend/src/App.tsx                     # New routes, AppShell replaces AppLayout
frontend/src/pages/Login.tsx             # Restyle to warm palette
frontend/src/pages/Register.tsx          # Restyle to warm palette
```

### Removed files

```
frontend/src/layouts/AppLayout.tsx       # Replaced by AppShell
frontend/src/pages/Dashboard.tsx         # Replaced by Today.tsx
```

---

## Task 1: Design tokens — Tailwind v4 theme + font loading

**Files:**
- Modify: `frontend/src/index.css`
- Modify: `frontend/index.html`
- Create: `frontend/public/fonts/` (font files downloaded)

This is the foundation everything else builds on. Tailwind v4 uses CSS-first configuration via `@theme` blocks in CSS — no `tailwind.config.js` file.

- [ ] **Step 1: Download variable font files**

Download Fraunces and Inter as variable `.woff2` files into `public/fonts/`:

```bash
cd frontend
mkdir -p public/fonts
# Fraunces variable (all axes: SOFT, WONK, opsz, wght)
curl -L -o public/fonts/Fraunces.woff2 "https://fonts.gstatic.com/s/fraunces/v31/6NUh6bt1bJm4bUcWmh7cCOAd.woff2"
# Inter variable (axes: opsz, wght)
curl -L -o public/fonts/Inter.woff2 "https://fonts.gstatic.com/s/inter/v18/UcCo3FwrK3iLTcviYwY.woff2"
```

If the exact URLs fail, use Google Fonts download or fontsource packages instead:

```bash
npm install @fontsource-variable/fraunces @fontsource-variable/inter
```

Then import from node_modules in CSS instead of `@font-face`.

- [ ] **Step 2: Write the full Tailwind v4 theme in index.css**

Replace the entire content of `frontend/src/index.css`:

```css
@import "tailwindcss";

/* === Font loading === */
@font-face {
  font-family: "Fraunces";
  src: url("/fonts/Fraunces.woff2") format("woff2");
  font-weight: 100 900;
  font-display: swap;
}

@font-face {
  font-family: "Inter";
  src: url("/fonts/Inter.woff2") format("woff2");
  font-weight: 100 900;
  font-display: swap;
}

/* === Design tokens via Tailwind v4 @theme === */
@theme {
  /* Colors — §2.1 */
  --color-bg-page: #faf7f2;
  --color-bg-rail: #f6f2ea;
  --color-bg-card: #ffffff;
  --color-bg-chip: #f0ebe2;
  --color-bg-button-primary: #2d2a26;
  --color-bg-button-primary-hover: #3d3a34;
  --color-bg-button-primary-active: #1f1d1a;
  --color-bg-edit: #fffdf9;

  --color-border-default: #e4ddd1;
  --color-border-subtle: #f0ebe2;
  --color-border-focus: #c89b63;

  --color-text-primary: #2d2a26;
  --color-text-secondary: #4a453d;
  --color-text-muted: #6b655c;
  --color-text-dim: #8a8379;
  --color-text-disabled: #c4beb4;
  --color-text-oncard-dark: #faf7f2;

  --color-accent-gold: #c89b63;
  --color-accent-gold-soft: #d9b889;
  --color-accent-gold-pale: #ece0cc;
  --color-accent-red: #c25a3e;

  /* Typography — §2.2 */
  --font-family-serif: "Fraunces", "Georgia", serif;
  --font-family-sans: "Inter", system-ui, sans-serif;
  --font-family-mono: "JetBrains Mono", ui-monospace, monospace;

  /* Radius — §2.4 */
  --radius-sm: 4px;
  --radius-md: 6px;
  --radius-lg: 8px;
  --radius-pill: 14px;

  /* Shadows — §2.5 */
  --shadow-floating: 0 6px 20px rgba(45, 42, 38, 0.08);

  /* Transitions — §2.6 */
  --transition-fast: 120ms ease-out;
  --transition-reorder: 160ms ease-out;
}

/* === Base styles === */
body {
  font-family: var(--font-family-sans);
  background-color: var(--color-bg-page);
  color: var(--color-text-primary);
  font-size: 14px;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}

/* Focus ring for accessibility — §14 */
*:focus-visible {
  outline: 2px solid var(--color-accent-gold);
  outline-offset: 2px;
}
```

- [ ] **Step 3: Update index.html**

Update `frontend/index.html` — change title and add font preload hints:

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Jarvis</title>
    <link rel="preload" href="/fonts/Fraunces.woff2" as="font" type="font/woff2" crossorigin />
    <link rel="preload" href="/fonts/Inter.woff2" as="font" type="font/woff2" crossorigin />
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

- [ ] **Step 4: Verify fonts load and tokens work**

Run: `cd frontend && npm run dev`

Open http://localhost:5173. Open DevTools → Elements → verify:
- `body` has `font-family: "Inter"` applied
- `background-color` is `#faf7f2` (warm off-white, not plain white)
- In Computed styles, CSS custom properties `--color-bg-page`, `--font-family-serif` etc. are defined

- [ ] **Step 5: Commit**

```bash
git add frontend/src/index.css frontend/index.html frontend/public/fonts/
git commit -m "feat: install design tokens — Tailwind v4 theme, Fraunces + Inter fonts"
```

---

## Task 2: Shared types + API client modules

**Files:**
- Create: `frontend/src/types/api.ts`
- Create: `frontend/src/api/settings.ts`
- Create: `frontend/src/api/suggestions.ts`
- Create: `frontend/src/api/journal.ts`
- Create: `frontend/src/api/narration.ts`
- Create: `frontend/src/api/goals.ts`
- Create: `frontend/src/api/widgets.ts`
- Create: `frontend/src/api/weekly-summary.ts`

These are thin typed wrappers over the axios client. They match the backend plan's API contracts exactly.

- [ ] **Step 1: Create shared API types**

Create `frontend/src/types/api.ts`:

```typescript
export interface UserSettings {
  id: string;
  push_level: number;
  enabled_widgets: string[];
  rail_collapsed_by_page: Record<string, boolean>;
}

export interface UserSettingsUpdate {
  push_level?: number;
  enabled_widgets?: string[];
  rail_collapsed_by_page?: Record<string, boolean>;
}

export interface Suggestion {
  id: string;
  type: string;
  body_text: string;
  parsed_data: Record<string, unknown>;
  goal_id: string | null;
  goal_name: string | null;
  input_source_id: string | null;
  created_at: string;
}

export interface JournalSaveResponse {
  input_source_id: string;
  saved_at: string;
}

export interface JournalEntry {
  input_source_id: string;
  text: string;
  date: string;
  extraction_status: string;
  saved_at: string;
}

export interface ExtractResponse {
  suggestions_created: number;
  suggestion_ids: string[];
}

export interface NarrationResponse {
  greeting: string;
  narration: string;
  affirmation: string;
  question: string;
  tending: TendingItem[];
}

export interface TendingItem {
  goal_name: string;
  summary: string;
}

export interface Goal {
  id: string;
  name: string;
  description: string | null;
  category: string | null;
  target_value: number | null;
  current_value: number | null;
  unit: string | null;
  deadline: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface GoalCreate {
  name: string;
  description?: string;
  category?: string;
  target_value?: number;
  unit?: string;
  deadline?: string;
}

export interface WeeklySummary {
  id: string;
  week_start: string;
  narrative: string;
  patterns: string[];
  wins: string[] | null;
  promises: string[];
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
}

export interface WidgetData {
  widget_id: string;
  data: Record<string, unknown>;
}

export type PageId = "today" | "journal" | "goals" | "progress" | "weekly_summary";
```

- [ ] **Step 2: Create API client modules**

Create `frontend/src/api/settings.ts`:

```typescript
import type { UserSettings, UserSettingsUpdate } from "../types/api";
import api from "./client";

export async function getSettings(): Promise<UserSettings> {
  const res = await api.get<UserSettings>("/settings");
  return res.data;
}

export async function updateSettings(data: UserSettingsUpdate): Promise<UserSettings> {
  const res = await api.patch<UserSettings>("/settings", data);
  return res.data;
}
```

Create `frontend/src/api/suggestions.ts`:

```typescript
import type { Suggestion } from "../types/api";
import api from "./client";

export async function listPending(): Promise<Suggestion[]> {
  const res = await api.get<Suggestion[]>("/suggestions");
  return res.data;
}

export async function getCount(): Promise<number> {
  const res = await api.get<{ count: number }>("/suggestions/count");
  return res.data.count;
}

export async function editSuggestion(id: string, body_text: string): Promise<Suggestion> {
  const res = await api.patch<Suggestion>(`/suggestions/${id}`, { body_text });
  return res.data;
}

export async function approveSuggestion(id: string): Promise<{ approved: boolean }> {
  const res = await api.post<{ approved: boolean }>(`/suggestions/${id}/approve`);
  return res.data;
}

export async function dismissSuggestion(id: string): Promise<{ dismissed: boolean }> {
  const res = await api.post<{ dismissed: boolean }>(`/suggestions/${id}/dismiss`);
  return res.data;
}
```

Create `frontend/src/api/journal.ts`:

```typescript
import type { ExtractResponse, JournalEntry, JournalSaveResponse } from "../types/api";
import api from "./client";

export async function saveEntry(date: string, text: string): Promise<JournalSaveResponse> {
  const res = await api.put<JournalSaveResponse>(`/journal/${date}`, { text });
  return res.data;
}

export async function getEntry(date: string): Promise<JournalEntry> {
  const res = await api.get<JournalEntry>(`/journal/${date}`);
  return res.data;
}

export async function listRecent(days: number = 7): Promise<JournalEntry[]> {
  const res = await api.get<JournalEntry[]>(`/journal/recent?days=${days}`);
  return res.data;
}

export async function extractEntry(date: string): Promise<ExtractResponse> {
  const res = await api.post<ExtractResponse>(`/journal/${date}/extract`);
  return res.data;
}
```

Create `frontend/src/api/narration.ts`:

```typescript
import type { NarrationResponse } from "../types/api";
import api from "./client";

export async function getTodayNarration(): Promise<NarrationResponse> {
  const res = await api.get<NarrationResponse>("/narration/today");
  return res.data;
}
```

Create `frontend/src/api/goals.ts`:

```typescript
import type { Goal, GoalCreate } from "../types/api";
import api from "./client";

export async function listGoals(): Promise<Goal[]> {
  const res = await api.get<Goal[]>("/goals");
  return res.data;
}

export async function createGoal(data: GoalCreate): Promise<Goal> {
  const res = await api.post<Goal>("/goals", data);
  return res.data;
}

export async function getGoal(id: string): Promise<Goal> {
  const res = await api.get<Goal>(`/goals/${id}`);
  return res.data;
}

export async function updateGoal(id: string, data: Partial<GoalCreate>): Promise<Goal> {
  const res = await api.patch<Goal>(`/goals/${id}`, data);
  return res.data;
}

export async function deleteGoal(id: string): Promise<void> {
  await api.delete(`/goals/${id}`);
}
```

Create `frontend/src/api/widgets.ts`:

```typescript
import type { WidgetData } from "../types/api";
import api from "./client";

export async function getWidgetData(widgetId: string): Promise<WidgetData> {
  const res = await api.get<WidgetData>(`/widgets/${widgetId}`);
  return res.data;
}
```

Create `frontend/src/api/weekly-summary.ts`:

```typescript
import type { WeeklySummary } from "../types/api";
import api from "./client";

export async function getLatest(): Promise<WeeklySummary> {
  const res = await api.get<WeeklySummary>("/weekly-summaries/latest");
  return res.data;
}

export async function getByWeek(weekStart: string): Promise<WeeklySummary> {
  const res = await api.get<WeeklySummary>(`/weekly-summaries?week=${weekStart}`);
  return res.data;
}
```

- [ ] **Step 3: Verify TypeScript compiles**

Run: `cd frontend && npx tsc --noEmit`

Expected: No type errors.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/types/ frontend/src/api/
git commit -m "feat: add typed API client modules for all Phase 2 endpoints"
```

---

## Task 3: Page metadata + hooks (useSettings, useRailWidgets)

**Files:**
- Create: `frontend/src/lib/pages.ts`
- Create: `frontend/src/hooks/useSettings.ts`
- Create: `frontend/src/hooks/useRailWidgets.ts`

- [ ] **Step 1: Create page metadata**

Create `frontend/src/lib/pages.ts`:

```typescript
import type { PageId } from "../types/api";

interface PageMeta {
  id: PageId;
  supportedWidgets: string[];
  defaultRailWidgets: string[];
}

export const PAGE_META: Record<PageId, PageMeta> = {
  today: {
    id: "today",
    supportedWidgets: [
      "yesterday", "open_loops", "body_today", "open_goals",
      "week_question", "jarvis_memory",
    ],
    defaultRailWidgets: ["yesterday", "body_today", "week_question"],
  },
  journal: {
    id: "journal",
    supportedWidgets: [
      "yesterday", "open_loops", "patterns", "week_question",
      "related_entry",
    ],
    defaultRailWidgets: ["yesterday", "open_loops", "patterns", "week_question"],
  },
  goals: {
    id: "goals",
    supportedWidgets: [
      "open_loops", "open_goals", "momentum",
      "related_entry", "jarvis_memory",
    ],
    defaultRailWidgets: ["open_goals", "momentum", "related_entry", "jarvis_memory"],
  },
  progress: {
    id: "progress",
    supportedWidgets: [
      "patterns", "body_today", "open_goals", "momentum", "streak",
    ],
    defaultRailWidgets: ["patterns", "momentum", "streak"],
  },
  weekly_summary: {
    id: "weekly_summary",
    supportedWidgets: [
      "related_entry", "jarvis_memory", "week_question",
    ],
    defaultRailWidgets: ["related_entry", "jarvis_memory", "week_question"],
  },
};
```

- [ ] **Step 2: Create useSettings hook**

Create `frontend/src/hooks/useSettings.ts`:

```typescript
import { useCallback, useEffect, useState } from "react";
import { getSettings, updateSettings } from "../api/settings";
import type { UserSettings, UserSettingsUpdate } from "../types/api";

export function useSettings() {
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    getSettings()
      .then(setSettings)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  const update = useCallback(async (data: UserSettingsUpdate) => {
    const updated = await updateSettings(data);
    setSettings(updated);
    return updated;
  }, []);

  return { settings, loading, update };
}
```

- [ ] **Step 3: Create useRailWidgets hook**

Create `frontend/src/hooks/useRailWidgets.ts`:

```typescript
import { useMemo } from "react";
import { PAGE_META } from "../lib/pages";
import type { PageId, UserSettings } from "../types/api";

export function useRailWidgets(pageId: PageId, settings: UserSettings | null) {
  const visibleWidgets = useMemo(() => {
    const page = PAGE_META[pageId];
    if (!settings) return page.defaultRailWidgets;

    return settings.enabled_widgets.filter((w) =>
      page.supportedWidgets.includes(w),
    );
  }, [pageId, settings]);

  const availableWidgets = useMemo(() => {
    const page = PAGE_META[pageId];
    if (!settings) return [];

    return page.supportedWidgets.filter(
      (w) => !settings.enabled_widgets.includes(w),
    );
  }, [pageId, settings]);

  const isCollapsed = settings?.rail_collapsed_by_page[pageId] ?? false;

  return { visibleWidgets, availableWidgets, isCollapsed };
}
```

- [ ] **Step 4: Verify TypeScript compiles**

Run: `cd frontend && npx tsc --noEmit`

Expected: No type errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/ frontend/src/hooks/useSettings.ts frontend/src/hooks/useRailWidgets.ts
git commit -m "feat: add page metadata and settings/rail-widgets hooks"
```

---

## Task 4: AppShell + TopNav — new layout replacing AppLayout

**Files:**
- Create: `frontend/src/components/AppShell.tsx`
- Create: `frontend/src/components/TopNav.tsx`
- Create: `frontend/src/components/VerbDropdown.tsx`
- Modify: `frontend/src/App.tsx`
- Remove: `frontend/src/layouts/AppLayout.tsx`
- Remove: `frontend/src/pages/Dashboard.tsx`

- [ ] **Step 1: Create VerbDropdown component**

Create `frontend/src/components/VerbDropdown.tsx`:

```tsx
import { useRef, useState } from "react";
import { Link } from "react-router-dom";

interface DropdownItem {
  label: string;
  path: string;
}

interface Props {
  label: string;
  defaultPath: string;
  items: DropdownItem[];
  isActive: boolean;
}

export function VerbDropdown({ label, defaultPath, items, isActive }: Props) {
  const [open, setOpen] = useState(false);
  const timeout = useRef<ReturnType<typeof setTimeout>>(null);

  function handleEnter() {
    if (timeout.current) clearTimeout(timeout.current);
    setOpen(true);
  }

  function handleLeave() {
    timeout.current = setTimeout(() => setOpen(false), 150);
  }

  return (
    <div
      className="relative"
      onMouseEnter={handleEnter}
      onMouseLeave={handleLeave}
    >
      <Link
        to={defaultPath}
        className={`text-xs tracking-wide transition-colors ${
          isActive
            ? "text-text-primary border-b border-text-primary pb-0.5"
            : "text-text-muted hover:text-text-primary"
        }`}
      >
        {label} {items.length > 0 && "▾"}
      </Link>
      {open && items.length > 0 && (
        <div className="absolute top-full left-0 mt-1 bg-bg-card border border-border-default rounded-md shadow-floating py-1 min-w-[140px] z-50">
          {items.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              onClick={() => setOpen(false)}
              className="block px-3 py-1.5 text-xs text-text-secondary hover:bg-bg-chip"
            >
              {item.label}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Create TopNav component**

Create `frontend/src/components/TopNav.tsx`:

```tsx
import { useLocation } from "react-router-dom";
import { VerbDropdown } from "./VerbDropdown";

interface Props {
  userName: string;
  onLogout: () => void;
  bellSlot: React.ReactNode;
}

const VERBS = [
  {
    label: "Today",
    defaultPath: "/",
    items: [],
    matchPaths: ["/"],
  },
  {
    label: "Reflect",
    defaultPath: "/journal",
    items: [
      { label: "Journal", path: "/journal" },
      { label: "Weekly summary", path: "/weekly-summary" },
    ],
    matchPaths: ["/journal", "/weekly-summary"],
  },
  {
    label: "Track",
    defaultPath: "/goals",
    items: [
      { label: "Goals", path: "/goals" },
      { label: "Progress", path: "/progress" },
    ],
    matchPaths: ["/goals", "/progress"],
  },
];

export function TopNav({ userName, onLogout, bellSlot }: Props) {
  const location = useLocation();

  return (
    <header className="h-14 bg-bg-card border-b border-border-subtle px-8 flex items-center justify-between shrink-0">
      <div className="flex items-center gap-6">
        <span className="font-serif text-sm font-medium tracking-tight text-text-primary">
          Jarvis
        </span>
        <nav className="flex items-center gap-4">
          {VERBS.map((verb) => (
            <VerbDropdown
              key={verb.label}
              label={verb.label}
              defaultPath={verb.defaultPath}
              items={verb.items}
              isActive={verb.matchPaths.some((p) =>
                p === "/" ? location.pathname === "/" : location.pathname.startsWith(p),
              )}
            />
          ))}
        </nav>
      </div>
      <div className="flex items-center gap-4">
        {bellSlot}
        <div className="relative group">
          <button className="text-[11px] text-text-muted hover:text-text-primary">
            {userName} ▾
          </button>
          <div className="hidden group-hover:block absolute right-0 top-full mt-1 bg-bg-card border border-border-default rounded-md shadow-floating py-1 min-w-[120px] z-50">
            <button
              onClick={onLogout}
              className="block w-full text-left px-3 py-1.5 text-xs text-text-secondary hover:bg-bg-chip"
            >
              Log out
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
```

- [ ] **Step 3: Create AppShell component**

Create `frontend/src/components/AppShell.tsx`:

```tsx
import { Outlet } from "react-router-dom";
import { BellDropdown } from "./BellDropdown";
import { CompanionRail } from "./CompanionRail";
import { TopNav } from "./TopNav";

interface Props {
  userName: string;
  onLogout: () => void;
}

export function AppShell({ userName, onLogout }: Props) {
  return (
    <div className="min-h-screen bg-bg-page flex flex-col">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={<BellDropdown />}
      />
      <div className="flex flex-1">
        <main className="flex-1 flex justify-center">
          <div className="w-full max-w-[640px] px-12 py-10 lg:px-18">
            <Outlet />
          </div>
        </main>
        <CompanionRail />
      </div>
    </div>
  );
}
```

Note: `BellDropdown` and `CompanionRail` are created in later tasks. For now, create stubs so the app compiles.

- [ ] **Step 4: Create stub BellDropdown**

Create `frontend/src/components/BellDropdown.tsx`:

```tsx
export function BellDropdown() {
  return (
    <button className="text-text-muted hover:text-text-primary text-sm" aria-label="Notifications">
      🔔
    </button>
  );
}
```

- [ ] **Step 5: Create stub CompanionRail**

Create `frontend/src/components/CompanionRail.tsx`:

```tsx
export function CompanionRail() {
  return (
    <aside className="w-[260px] shrink-0 border-l border-border-subtle bg-bg-rail min-h-[calc(100vh-56px)] px-6 py-6">
      <p className="text-[9px] uppercase tracking-widest text-text-dim">Rail</p>
    </aside>
  );
}
```

- [ ] **Step 6: Create Today page stub (replaces Dashboard)**

Create `frontend/src/pages/Today.tsx`:

```tsx
export function Today() {
  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-4">
        Today page — coming next
      </p>
    </div>
  );
}
```

- [ ] **Step 7: Update App.tsx with new routes and AppShell**

Replace the entire content of `frontend/src/App.tsx`:

```tsx
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { useAuth } from "./hooks/useAuth";
import { Goals } from "./pages/Goals";
import { Journal } from "./pages/Journal";
import { Login } from "./pages/Login";
import { Progress } from "./pages/Progress";
import { Register } from "./pages/Register";
import { Today } from "./pages/Today";
import { WeeklySummary } from "./pages/WeeklySummary";

function App() {
  const { user, loading, login, register, logout } = useAuth();

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/login"
          element={user ? <Navigate to="/" replace /> : <Login onLogin={login} />}
        />
        <Route
          path="/register"
          element={user ? <Navigate to="/" replace /> : <Register onRegister={register} />}
        />
        <Route
          element={
            <ProtectedRoute user={user} loading={loading}>
              <AppShell userName={user?.name ?? ""} onLogout={logout} />
            </ProtectedRoute>
          }
        >
          <Route path="/" element={<Today />} />
          <Route path="/journal" element={<Journal />} />
          <Route path="/goals" element={<Goals />} />
          <Route path="/progress" element={<Progress />} />
          <Route path="/weekly-summary" element={<WeeklySummary />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
```

- [ ] **Step 8: Create stub Progress and WeeklySummary pages**

Create `frontend/src/pages/Progress.tsx`:

```tsx
export function Progress() {
  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">
        Progress page — coming soon
      </p>
    </div>
  );
}
```

Create `frontend/src/pages/WeeklySummary.tsx`:

```tsx
export function WeeklySummary() {
  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim">
        Weekly summary — coming soon
      </p>
    </div>
  );
}
```

- [ ] **Step 9: Delete old layout and Dashboard**

```bash
rm frontend/src/layouts/AppLayout.tsx
rm frontend/src/pages/Dashboard.tsx
```

- [ ] **Step 10: Verify the app builds and runs**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Open http://localhost:5173. Verify:
- Top nav shows "Jarvis" logo (Fraunces), verb nav (Today, Reflect ▾, Track ▾)
- "Today" verb is underlined on `/`
- Hovering "Reflect" shows dropdown with Journal / Weekly summary
- Hovering "Track" shows dropdown with Goals / Progress
- User name + dropdown with "Log out" in top-right
- Bell icon placeholder in top-right
- Warm off-white page background (`#faf7f2`)
- Right rail with pale background (`#f6f2ea`)
- Main content is centered with `max-width: 640px`

- [ ] **Step 11: Commit**

```bash
git add frontend/src/components/AppShell.tsx frontend/src/components/TopNav.tsx frontend/src/components/VerbDropdown.tsx frontend/src/components/BellDropdown.tsx frontend/src/components/CompanionRail.tsx frontend/src/pages/Today.tsx frontend/src/pages/Progress.tsx frontend/src/pages/WeeklySummary.tsx frontend/src/App.tsx
git rm frontend/src/layouts/AppLayout.tsx frontend/src/pages/Dashboard.tsx
git commit -m "feat: new AppShell layout — top nav with verb dropdowns, companion rail skeleton"
```

---

## Task 5: Companion rail — widget framework + edit mode

**Files:**
- Create: `frontend/src/widgets/registry.ts`
- Modify: `frontend/src/components/CompanionRail.tsx`
- Create: `frontend/src/components/RailWidget.tsx`
- Create: `frontend/src/components/RailEditMode.tsx`

- [ ] **Step 1: Create widget registry**

Create `frontend/src/widgets/registry.ts`:

```typescript
import type { PageId } from "../types/api";

export interface WidgetDef {
  id: string;
  name: string;
  description: string;
  compatiblePages: PageId[];
  defaultPriority: number;
}

export const WIDGET_CATALOG: WidgetDef[] = [
  {
    id: "yesterday",
    name: "Yesterday",
    description: "Excerpt from yesterday's journal",
    compatiblePages: ["today", "journal"],
    defaultPriority: 1,
  },
  {
    id: "open_loops",
    name: "Open loops",
    description: "Tasks mentioned but not yet done",
    compatiblePages: ["today", "journal", "goals"],
    defaultPriority: 2,
  },
  {
    id: "patterns",
    name: "Patterns",
    description: "AI observations from recent entries",
    compatiblePages: ["journal", "progress"],
    defaultPriority: 3,
  },
  {
    id: "body_today",
    name: "Body today",
    description: "Sleep, move, water, food logged today",
    compatiblePages: ["today", "journal", "progress"],
    defaultPriority: 4,
  },
  {
    id: "open_goals",
    name: "Open goals",
    description: "In-motion goals with progress",
    compatiblePages: ["today", "goals", "progress"],
    defaultPriority: 5,
  },
  {
    id: "momentum",
    name: "Momentum",
    description: "Goal-specific velocity",
    compatiblePages: ["goals", "progress"],
    defaultPriority: 6,
  },
  {
    id: "streak",
    name: "Streak",
    description: "Consistency stat, forgiving format",
    compatiblePages: ["progress"],
    defaultPriority: 7,
  },
  {
    id: "week_question",
    name: "This week's question",
    description: "Reflective prompt, rotates Sunday",
    compatiblePages: ["today", "journal"],
    defaultPriority: 8,
  },
  {
    id: "related_entry",
    name: "Related past entry",
    description: "Semantically similar past entry",
    compatiblePages: ["journal", "goals", "weekly_summary"],
    defaultPriority: 9,
  },
  {
    id: "jarvis_memory",
    name: "From Jarvis' memory",
    description: "Long-term user-taught facts",
    compatiblePages: ["today", "journal", "goals", "weekly_summary"],
    defaultPriority: 10,
  },
];

export function getWidgetDef(id: string): WidgetDef | undefined {
  return WIDGET_CATALOG.find((w) => w.id === id);
}
```

- [ ] **Step 2: Create RailWidget component**

Create `frontend/src/components/RailWidget.tsx`:

```tsx
import { useEffect, useState } from "react";
import { getWidgetData } from "../api/widgets";
import { getWidgetDef } from "../widgets/registry";

interface Props {
  widgetId: string;
}

export function RailWidget({ widgetId }: Props) {
  const def = getWidgetDef(widgetId);
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    getWidgetData(widgetId)
      .then((res) => setData(res.data))
      .catch(() => setError(true));
  }, [widgetId]);

  if (!def) return null;

  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
        {def.name}
      </p>
      <div className="text-xs leading-relaxed text-text-secondary">
        {error && <span className="text-text-dim italic">—</span>}
        {!error && !data && <span className="text-text-dim">…</span>}
        {!error && data && renderWidgetBody(widgetId, data)}
      </div>
    </div>
  );
}

function renderWidgetBody(widgetId: string, data: Record<string, unknown>): React.ReactNode {
  const text = (data["text"] as string) ?? (data["summary"] as string) ?? null;
  const items = data["items"] as string[] | undefined;

  if (text) return <p>{text}</p>;
  if (items) {
    return (
      <ul className="space-y-1">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    );
  }
  return <span className="text-text-dim italic">—</span>;
}
```

- [ ] **Step 3: Create RailEditMode component**

Create `frontend/src/components/RailEditMode.tsx`:

```tsx
import { getWidgetDef } from "../widgets/registry";

interface Props {
  enabledWidgets: string[];
  availableWidgets: string[];
  onReorder: (widgets: string[]) => void;
  onRemove: (widgetId: string) => void;
  onAdd: (widgetId: string) => void;
  onDone: () => void;
}

export function RailEditMode({
  enabledWidgets,
  availableWidgets,
  onReorder,
  onRemove,
  onAdd,
  onDone,
}: Props) {
  function moveUp(index: number) {
    if (index === 0) return;
    const next = [...enabledWidgets];
    [next[index - 1], next[index]] = [next[index], next[index - 1]];
    onReorder(next);
  }

  function moveDown(index: number) {
    if (index === enabledWidgets.length - 1) return;
    const next = [...enabledWidgets];
    [next[index], next[index + 1]] = [next[index + 1], next[index]];
    onReorder(next);
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <p className="font-sans text-sm font-medium text-text-primary">Your widgets</p>
        <button
          onClick={onDone}
          className="text-xs text-accent-gold hover:underline"
        >
          Done
        </button>
      </div>

      <div className="space-y-1 mb-6">
        {enabledWidgets.map((id, i) => {
          const def = getWidgetDef(id);
          if (!def) return null;
          return (
            <div
              key={id}
              className="flex items-center justify-between py-1.5 px-2 rounded hover:bg-bg-chip"
            >
              <div className="flex items-center gap-2">
                <span className="text-text-disabled cursor-grab" aria-label="Drag to reorder">⋮⋮</span>
                <button onClick={() => moveUp(i)} className="text-text-dim text-xs" aria-label="Move up">↑</button>
                <button onClick={() => moveDown(i)} className="text-text-dim text-xs" aria-label="Move down">↓</button>
                <span className="text-xs text-text-secondary">{def.name}</span>
              </div>
              <button
                onClick={() => onRemove(id)}
                className="text-text-dim hover:text-accent-red text-sm"
                aria-label={`Remove ${def.name}`}
              >
                −
              </button>
            </div>
          );
        })}
      </div>

      {availableWidgets.length > 0 && (
        <>
          <div className="border-t border-border-subtle pt-4 mb-2">
            <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">Available</p>
          </div>
          <div className="space-y-1">
            {availableWidgets.map((id) => {
              const def = getWidgetDef(id);
              if (!def) return null;
              return (
                <button
                  key={id}
                  onClick={() => onAdd(id)}
                  className="flex items-center gap-2 w-full text-left py-1.5 px-2 rounded hover:bg-bg-chip"
                >
                  <span className="text-accent-gold text-sm">+</span>
                  <span className="text-xs text-text-secondary">{def.name}</span>
                </button>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
```

- [ ] **Step 4: Rewrite CompanionRail with real logic**

Replace the full content of `frontend/src/components/CompanionRail.tsx`:

```tsx
import { useState } from "react";
import { useLocation } from "react-router-dom";
import { useRailWidgets } from "../hooks/useRailWidgets";
import { useSettings } from "../hooks/useSettings";
import type { PageId } from "../types/api";
import { RailEditMode } from "./RailEditMode";
import { RailWidget } from "./RailWidget";

const PATH_TO_PAGE: Record<string, PageId> = {
  "/": "today",
  "/journal": "journal",
  "/goals": "goals",
  "/progress": "progress",
  "/weekly-summary": "weekly_summary",
};

export function CompanionRail() {
  const location = useLocation();
  const pageId = PATH_TO_PAGE[location.pathname] ?? "today";
  const { settings, update } = useSettings();
  const { visibleWidgets, availableWidgets, isCollapsed } = useRailWidgets(pageId, settings);
  const [editing, setEditing] = useState(false);

  async function toggleCollapse() {
    await update({
      rail_collapsed_by_page: {
        ...settings?.rail_collapsed_by_page,
        [pageId]: !isCollapsed,
      },
    });
  }

  if (isCollapsed) {
    return (
      <button
        onClick={toggleCollapse}
        className="w-4 shrink-0 border-l border-border-subtle bg-bg-rail flex items-center justify-center hover:bg-bg-chip"
        aria-label="Expand companion rail"
      >
        <span className="text-text-dim text-[10px]">‹</span>
      </button>
    );
  }

  return (
    <aside className="w-[260px] shrink-0 border-l border-border-subtle bg-bg-rail min-h-[calc(100vh-56px)] flex flex-col">
      <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
        {editing ? (
          <RailEditMode
            enabledWidgets={visibleWidgets}
            availableWidgets={availableWidgets}
            onReorder={(widgets) => update({ enabled_widgets: widgets })}
            onRemove={(id) => {
              const next = (settings?.enabled_widgets ?? []).filter((w) => w !== id);
              update({ enabled_widgets: next });
            }}
            onAdd={(id) => {
              const next = [...(settings?.enabled_widgets ?? []), id];
              update({ enabled_widgets: next });
            }}
            onDone={() => setEditing(false)}
          />
        ) : (
          visibleWidgets.map((id) => <RailWidget key={id} widgetId={id} />)
        )}
      </div>
      <div className="px-6 py-4 border-t border-border-subtle">
        {!editing && (
          <button
            onClick={() => setEditing(true)}
            className="text-xs text-text-dim hover:text-text-primary flex items-center gap-1"
          >
            <span>⚙</span> Manage widgets
          </button>
        )}
      </div>
    </aside>
  );
}
```

- [ ] **Step 5: Verify the app builds**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Open http://localhost:5173. Verify:
- Rail shows on the right with correct background
- Widgets attempt to load (may show "…" or "—" if backend not running)
- "Manage widgets" link at bottom of rail
- Clicking it switches to edit mode showing "Your widgets" + "Available"
- Arrow buttons move widgets up/down, − removes, + adds
- "Done" returns to resting state

- [ ] **Step 6: Commit**

```bash
git add frontend/src/widgets/ frontend/src/components/RailWidget.tsx frontend/src/components/RailEditMode.tsx frontend/src/components/CompanionRail.tsx
git commit -m "feat: companion rail with widget framework and edit mode"
```

---

## Task 6: Bell dropdown — suggestions UI

**Files:**
- Modify: `frontend/src/components/BellDropdown.tsx`
- Create: `frontend/src/components/BellCard.tsx`
- Create: `frontend/src/components/InlineEdit.tsx`
- Create: `frontend/src/hooks/useSuggestions.ts`

- [ ] **Step 1: Create useSuggestions hook**

Create `frontend/src/hooks/useSuggestions.ts`:

```typescript
import { useCallback, useEffect, useState } from "react";
import {
  approveSuggestion,
  dismissSuggestion,
  editSuggestion,
  getCount,
  listPending,
} from "../api/suggestions";
import type { Suggestion } from "../types/api";

export function useSuggestions() {
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [count, setCount] = useState(0);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    const [items, c] = await Promise.all([listPending(), getCount()]);
    setSuggestions(items);
    setCount(c);
    setLoading(false);
  }, []);

  useEffect(() => {
    refresh().catch(() => setLoading(false));
  }, [refresh]);

  const approve = useCallback(
    async (id: string) => {
      await approveSuggestion(id);
      await refresh();
    },
    [refresh],
  );

  const dismiss = useCallback(
    async (id: string) => {
      await dismissSuggestion(id);
      await refresh();
    },
    [refresh],
  );

  const edit = useCallback(
    async (id: string, bodyText: string) => {
      await editSuggestion(id, bodyText);
      await refresh();
    },
    [refresh],
  );

  return { suggestions, count, loading, approve, dismiss, edit, refresh };
}
```

- [ ] **Step 2: Create InlineEdit component**

Create `frontend/src/components/InlineEdit.tsx`:

```tsx
import { useEffect, useRef, useState } from "react";

interface Props {
  value: string;
  onSave: (value: string) => void;
  className?: string;
}

export function InlineEdit({ value, onSave, className = "" }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) inputRef.current?.focus();
  }, [editing]);

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Enter") {
      e.preventDefault();
      if (draft.trim() && draft !== value) {
        onSave(draft.trim());
      }
      setEditing(false);
    }
    if (e.key === "Escape") {
      setDraft(value);
      setEditing(false);
    }
  }

  if (!editing) {
    return (
      <button
        onClick={() => setEditing(true)}
        className={`text-left w-full cursor-text ${className}`}
      >
        {value}
      </button>
    );
  }

  return (
    <div>
      <input
        ref={inputRef}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={handleKeyDown}
        onBlur={() => { setDraft(value); setEditing(false); }}
        className="w-full bg-bg-edit border border-dashed border-border-focus rounded-sm px-2 py-1 text-sm text-text-primary focus:outline-none"
        aria-live="polite"
      />
      <p className="text-[10px] italic text-text-dim mt-1">Enter to save · Esc to cancel</p>
    </div>
  );
}
```

- [ ] **Step 3: Create BellCard component**

Create `frontend/src/components/BellCard.tsx`:

```tsx
import type { Suggestion } from "../types/api";
import { InlineEdit } from "./InlineEdit";

interface Props {
  suggestion: Suggestion;
  onApprove: () => void;
  onDismiss: () => void;
  onEdit: (bodyText: string) => void;
}

export function BellCard({ suggestion, onApprove, onDismiss, onEdit }: Props) {
  const isHighPriority =
    typeof suggestion.parsed_data["priority"] === "number" &&
    (suggestion.parsed_data["priority"] as number) >= 4;

  const timeAgo = formatTimeAgo(suggestion.created_at);

  return (
    <div
      className={`px-4 py-3 border-b border-border-subtle ${
        isHighPriority ? "border-l-[3px] border-l-accent-red" : ""
      }`}
    >
      <div className="flex items-center gap-2 mb-1">
        <span className="text-[9px] uppercase tracking-[0.1em] text-text-dim font-sans">
          {suggestion.type}
        </span>
        {isHighPriority && (
          <span className="text-[9px] uppercase tracking-[0.1em] text-accent-red font-medium">
            High priority
          </span>
        )}
        {suggestion.input_source_id && (
          <span className="text-[9px] text-text-dim">· from journal</span>
        )}
        <span className="text-[9px] text-text-dim">· {timeAgo}</span>
      </div>

      <div className="mb-2">
        <InlineEdit
          value={suggestion.body_text}
          onSave={onEdit}
          className="text-sm text-text-primary"
        />
      </div>

      {suggestion.goal_name && (
        <p className="text-[11px] text-accent-gold mb-2">
          ↳ linked to {suggestion.goal_name}
        </p>
      )}

      <div className="flex items-center gap-2">
        <button
          onClick={onApprove}
          className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active"
        >
          ✓ Approve
        </button>
        <button
          onClick={onDismiss}
          className="px-3 py-1.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip"
        >
          ✕
        </button>
      </div>
    </div>
  );
}

function formatTimeAgo(isoDate: string): string {
  const diff = Date.now() - new Date(isoDate).getTime();
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}
```

- [ ] **Step 4: Rewrite BellDropdown with real logic**

Replace the full content of `frontend/src/components/BellDropdown.tsx`:

```tsx
import { useEffect, useRef, useState } from "react";
import { useSuggestions } from "../hooks/useSuggestions";
import { BellCard } from "./BellCard";

export function BellDropdown() {
  const { suggestions, count, approve, dismiss, edit } = useSuggestions();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    if (open) document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [open]);

  useEffect(() => {
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    if (open) document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open]);

  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen(!open)}
        className="relative text-text-muted hover:text-text-primary"
        aria-label={`Notifications${count > 0 ? `, ${count} pending` : ""}`}
      >
        <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
          <path strokeLinecap="round" strokeLinejoin="round" d="M14.857 17.082a23.848 23.848 0 0 0 5.454-1.31A8.967 8.967 0 0 1 18 9.75V9A6 6 0 0 0 6 9v.75a8.967 8.967 0 0 1-2.312 6.022c1.733.64 3.56 1.085 5.455 1.31m5.714 0a24.255 24.255 0 0 1-5.714 0m5.714 0a3 3 0 1 1-5.714 0" />
        </svg>
        {count > 0 && (
          <span className="absolute -top-1 -right-1 w-3.5 h-3.5 bg-accent-red text-white text-[9px] font-medium rounded-full flex items-center justify-center">
            {count > 9 ? "9+" : count}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 top-full mt-2 w-[380px] max-h-[560px] overflow-y-auto bg-bg-card border border-border-default rounded-lg shadow-floating z-50">
          <div className="px-4 py-3 border-b border-border-subtle flex items-center justify-between">
            <span className="text-sm font-medium text-text-primary">Pending suggestions</span>
            <span className="text-sm text-text-dim">{count}</span>
          </div>

          {suggestions.length === 0 ? (
            <p className="px-4 py-8 text-sm italic text-text-dim text-center">
              No pending suggestions
            </p>
          ) : (
            suggestions.map((s) => (
              <BellCard
                key={s.id}
                suggestion={s}
                onApprove={() => approve(s.id)}
                onDismiss={() => dismiss(s.id)}
                onEdit={(text) => edit(s.id, text)}
              />
            ))
          )}
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 5: Verify the bell works**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Open http://localhost:5173. Verify:
- Bell icon in top nav with SVG icon
- Click toggles dropdown open/closed
- Dropdown shows "No pending suggestions" if backend has none
- Escape closes dropdown
- Clicking outside closes dropdown

- [ ] **Step 6: Commit**

```bash
git add frontend/src/hooks/useSuggestions.ts frontend/src/components/InlineEdit.tsx frontend/src/components/BellCard.tsx frontend/src/components/BellDropdown.tsx
git commit -m "feat: bell dropdown with suggestion cards, inline edit, approve/dismiss"
```

---

## Task 7: Today page

**Files:**
- Modify: `frontend/src/pages/Today.tsx`
- Create: `frontend/src/hooks/useNarration.ts`

- [ ] **Step 1: Create useNarration hook**

Create `frontend/src/hooks/useNarration.ts`:

```typescript
import { useEffect, useState } from "react";
import { getTodayNarration } from "../api/narration";
import type { NarrationResponse } from "../types/api";

export function useNarration() {
  const [narration, setNarration] = useState<NarrationResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    getTodayNarration()
      .then(setNarration)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  return { narration, loading, error };
}
```

- [ ] **Step 2: Rewrite Today page**

Replace the full content of `frontend/src/pages/Today.tsx`:

```tsx
import { Link } from "react-router-dom";
import { useNarration } from "../hooks/useNarration";

export function Today() {
  const { narration, loading, error } = useNarration();

  const today = new Date();
  const dateLabel = today
    .toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" })
    .toUpperCase();

  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">
        {dateLabel}
      </p>

      {loading && (
        <p className="font-serif text-2xl text-text-primary leading-snug">
          Good evening.
        </p>
      )}

      {error && (
        <div>
          <p className="font-serif text-2xl text-text-primary leading-snug mb-4">
            Good evening.
          </p>
          <p className="font-serif text-sm text-text-secondary leading-relaxed">
            Jarvis is still waking up. Check back shortly.
          </p>
        </div>
      )}

      {narration && (
        <div>
          <h1 className="font-serif text-[32px] font-normal text-text-primary leading-[1.15] tracking-tight mb-6">
            {narration.greeting}
          </h1>

          <p className="font-serif text-[15px] text-text-secondary leading-[1.7] mb-4">
            {narration.narration}
          </p>

          {narration.affirmation && (
            <p className="font-serif text-sm italic text-text-secondary mb-6">
              {narration.affirmation}
            </p>
          )}

          <p className="font-serif text-sm text-text-secondary mb-8">
            {narration.question}
          </p>

          <div className="flex flex-col gap-3 mb-12">
            <Link
              to="/journal"
              className="inline-flex items-center justify-center px-5 py-2.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active w-fit"
            >
              Write tonight's entry →
            </Link>
            <button className="inline-flex items-center justify-center px-4 py-2.5 border border-border-default text-text-muted text-xs rounded-md hover:bg-bg-chip w-fit">
              Just log something
            </button>
          </div>

          {narration.tending.length > 0 && (
            <div>
              <div className="border-t border-border-default pt-8 mb-4">
                <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-4">
                  What you've been tending to
                </p>
              </div>
              <div className="space-y-4">
                {narration.tending.map((item) => (
                  <div key={item.goal_name}>
                    <p className="font-serif text-sm text-text-primary font-medium">
                      {item.goal_name}
                    </p>
                    <p className="font-serif text-xs text-text-secondary mt-0.5">
                      — {item.summary}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 3: Verify the page renders**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Open http://localhost:5173. Verify:
- Date eyebrow in uppercase micro text
- Greeting in large Fraunces serif
- If backend narration API not running: graceful fallback "Jarvis is still waking up"
- Two CTAs: dark "Write tonight's entry →" and ghost "Just log something"
- Warm typography and colors throughout

- [ ] **Step 4: Commit**

```bash
git add frontend/src/hooks/useNarration.ts frontend/src/pages/Today.tsx
git commit -m "feat: Today page — narration, greeting, tending block"
```

---

## Task 8: Journal page — writing area + autosave + extraction

**Files:**
- Modify: `frontend/src/pages/Journal.tsx`
- Create: `frontend/src/hooks/useJournal.ts`

- [ ] **Step 1: Create useJournal hook**

Create `frontend/src/hooks/useJournal.ts`:

```typescript
import { useCallback, useEffect, useRef, useState } from "react";
import { extractEntry, getEntry, saveEntry } from "../api/journal";

function todayDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function useJournal() {
  const [text, setText] = useState("");
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved">("idle");
  const [lastSaved, setLastSaved] = useState<Date | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractResult, setExtractResult] = useState<{ count: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const timerRef = useRef<ReturnType<typeof setTimeout>>(null);
  const date = todayDate();

  useEffect(() => {
    getEntry(date)
      .then((entry) => setText(entry.text))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [date]);

  const save = useCallback(
    async (content: string) => {
      setSaveStatus("saving");
      await saveEntry(date, content);
      setSaveStatus("saved");
      setLastSaved(new Date());
    },
    [date],
  );

  const handleChange = useCallback(
    (content: string) => {
      setText(content);
      setSaveStatus("idle");
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => save(content), 3000);
    },
    [save],
  );

  const extract = useCallback(async () => {
    if (text.trim().length === 0) return;
    await save(text);
    setExtracting(true);
    setExtractResult(null);
    try {
      const result = await extractEntry(date);
      setExtractResult({ count: result.suggestions_created });
    } finally {
      setExtracting(false);
    }
  }, [text, save, date]);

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
  };
}
```

- [ ] **Step 2: Rewrite Journal page**

Replace the full content of `frontend/src/pages/Journal.tsx`:

```tsx
import { useEffect, useRef } from "react";
import { useJournal } from "../hooks/useJournal";

export function Journal() {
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
  } = useJournal();
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const dismissTimer = useRef<ReturnType<typeof setTimeout>>(null);

  const today = new Date();
  const dateLabel = today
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
    if (saveStatus === "saving") return "Autosaving…";
    if (saveStatus === "saved" && lastSaved) {
      const ago = Math.floor((Date.now() - lastSaved.getTime()) / 60000);
      return ago < 1 ? "Saved just now" : `Saved · ${ago}m ago`;
    }
    return "";
  }

  if (loading) {
    return (
      <div>
        <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">{dateLabel}</p>
        <p className="text-text-dim text-sm italic">Loading…</p>
      </div>
    );
  }

  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-6">{dateLabel}</p>

      <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
        How was today?
      </h1>

      <textarea
        ref={textareaRef}
        value={text}
        onChange={(e) => handleChange(e.target.value)}
        placeholder="Start writing…"
        className="w-full min-h-[280px] bg-transparent font-serif text-[15px] text-text-secondary leading-[1.7] placeholder:text-text-dim placeholder:italic resize-y focus:outline-none"
      />

      <div className="border-t border-border-default mt-4 pt-4 flex items-center justify-between">
        <p className="text-[11px] text-text-dim">{statusText()}</p>
        <button
          onClick={extract}
          disabled={extracting || text.trim().length === 0}
          className="px-4 py-2 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover active:bg-bg-button-primary-active disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {extracting ? "Thinking…" : "Save & extract"}
        </button>
      </div>

      {extractResult && extractResult.count > 0 && (
        <button
          onClick={dismissExtractResult}
          className="mt-3 text-sm text-accent-gold hover:underline"
        >
          Jarvis found {extractResult.count} thing{extractResult.count > 1 ? "s" : ""} to review →
        </button>
      )}
    </div>
  );
}
```

- [ ] **Step 3: Verify the page works**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Navigate to `/journal`. Verify:
- Date eyebrow
- "How was today?" heading in Fraunces
- Textarea with no chrome, Fraunces typography, placeholder "Start writing…"
- Typing triggers autosave after 3s idle — "Autosaving…" → "Saved just now" in footer
- "Save & extract" button (disabled when empty, shows "Thinking…" during extraction)
- Extraction result notice appears and auto-dismisses after 8s

- [ ] **Step 4: Commit**

```bash
git add frontend/src/hooks/useJournal.ts frontend/src/pages/Journal.tsx
git commit -m "feat: Journal page — writing area, autosave, extraction trigger"
```

---

## Task 9: Goals page — list, create, card component

**Files:**
- Modify: `frontend/src/pages/Goals.tsx`
- Create: `frontend/src/components/GoalCard.tsx`
- Create: `frontend/src/components/CreateGoalForm.tsx`

- [ ] **Step 1: Create GoalCard component**

Create `frontend/src/components/GoalCard.tsx`:

```tsx
import type { Goal } from "../types/api";

interface Props {
  goal: Goal;
  onClick: () => void;
}

export function GoalCard({ goal, onClick }: Props) {
  const started = new Date(goal.created_at).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
  const deadline = goal.deadline
    ? new Date(goal.deadline).toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
      })
    : null;

  return (
    <button
      onClick={onClick}
      className="w-full text-left bg-bg-card border border-border-default rounded-lg px-4 py-3.5 hover:border-border-focus transition-colors"
    >
      <h3 className="font-serif text-sm font-medium text-text-primary mb-1">
        {goal.name}
      </h3>
      {goal.description && (
        <p className="text-xs text-text-secondary mb-2">{goal.description}</p>
      )}
      <p className="text-[11px] text-text-dim">
        Started: {started}
        {deadline && <> · Target: {deadline}</>}
      </p>
    </button>
  );
}
```

- [ ] **Step 2: Create CreateGoalForm component**

Create `frontend/src/components/CreateGoalForm.tsx`:

```tsx
import { useState } from "react";

interface Props {
  onSubmit: (text: string) => void;
  onCancel: () => void;
}

export function CreateGoalForm({ onSubmit, onCancel }: Props) {
  const [text, setText] = useState("");

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (text.trim()) onSubmit(text.trim());
    }
    if (e.key === "Escape") onCancel();
  }

  return (
    <div className="bg-bg-card border border-border-focus rounded-lg px-4 py-3">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="What are you working toward?"
        autoFocus
        rows={2}
        className="w-full bg-transparent font-serif text-sm text-text-secondary leading-relaxed placeholder:text-text-dim placeholder:italic resize-none focus:outline-none"
      />
      <div className="flex items-center gap-2 mt-2">
        <button
          onClick={() => text.trim() && onSubmit(text.trim())}
          disabled={!text.trim()}
          className="px-3 py-1.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
        >
          Create goal
        </button>
        <button
          onClick={onCancel}
          className="px-3 py-1.5 text-xs text-text-muted hover:text-text-primary"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
```

- [ ] **Step 3: Rewrite Goals page**

Replace the full content of `frontend/src/pages/Goals.tsx`:

```tsx
import { useCallback, useEffect, useState } from "react";
import { createGoal, listGoals } from "../api/goals";
import { CreateGoalForm } from "../components/CreateGoalForm";
import { GoalCard } from "../components/GoalCard";
import type { Goal } from "../types/api";

export function Goals() {
  const [goals, setGoals] = useState<Goal[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);

  const refresh = useCallback(() => {
    listGoals()
      .then(setGoals)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleCreate(text: string) {
    await createGoal({ name: text });
    setCreating(false);
    refresh();
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-8">
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight">
          Goals
        </h1>
        {!creating && (
          <button
            onClick={() => setCreating(true)}
            className="text-xs text-accent-gold hover:underline"
          >
            + New goal
          </button>
        )}
      </div>

      {creating && (
        <div className="mb-6">
          <CreateGoalForm
            onSubmit={handleCreate}
            onCancel={() => setCreating(false)}
          />
        </div>
      )}

      {loading && <p className="text-sm italic text-text-dim">Loading…</p>}

      {!loading && goals.length === 0 && !creating && (
        <p className="text-sm text-text-dim italic">
          No goals yet. What are you working toward?
        </p>
      )}

      <div className="space-y-3">
        {goals.map((goal) => (
          <GoalCard key={goal.id} goal={goal} onClick={() => {}} />
        ))}
      </div>
    </div>
  );
}
```

- [ ] **Step 4: Verify the page works**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Navigate to `/goals`. Verify:
- "Goals" heading in Fraunces
- "+ New goal" button top-right
- Clicking it shows natural language textarea with "What are you working toward?"
- Goal cards render with name, description, dates
- Warm card styling (white cards on off-white page)

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/GoalCard.tsx frontend/src/components/CreateGoalForm.tsx frontend/src/pages/Goals.tsx
git commit -m "feat: Goals page — card list, natural language creation"
```

---

## Task 10: Progress page

**Files:**
- Modify: `frontend/src/pages/Progress.tsx`

The Progress page consumes widget data for its sections. In Phase 2 it's a read-only view.

- [ ] **Step 1: Rewrite Progress page**

Replace the full content of `frontend/src/pages/Progress.tsx`:

```tsx
import { useEffect, useState } from "react";
import { getWidgetData } from "../api/widgets";

interface ConsistencyDay {
  date: string;
  has_log: boolean;
}

export function Progress() {
  const [consistency, setConsistency] = useState<ConsistencyDay[]>([]);
  const [domains, setDomains] = useState<Record<string, unknown>[]>([]);
  const [goalMomentum, setGoalMomentum] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      getWidgetData("streak").catch(() => ({ data: {} })),
      getWidgetData("body_today").catch(() => ({ data: {} })),
      getWidgetData("momentum").catch(() => ({ data: {} })),
    ])
      .then(([streakRes, bodyRes, momentumRes]) => {
        setConsistency(
          (streakRes.data["days"] as ConsistencyDay[]) ?? [],
        );
        setDomains(
          (bodyRes.data["domains"] as Record<string, unknown>[]) ?? [],
        );
        setGoalMomentum(
          (momentumRes.data["goals"] as Record<string, unknown>[]) ?? [],
        );
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Progress
        </h1>
        <p className="text-sm italic text-text-dim">Loading…</p>
      </div>
    );
  }

  return (
    <div>
      <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
        Progress
      </h1>

      {/* Consistency */}
      <section className="mb-10">
        <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
          This week's consistency
        </p>
        <div className="flex gap-1.5">
          {consistency.length > 0
            ? consistency.map((day) => (
                <div
                  key={day.date}
                  className={`w-8 h-3 rounded-sm ${
                    day.has_log ? "bg-accent-gold" : "bg-accent-gold-pale"
                  }`}
                  title={day.date}
                />
              ))
            : Array.from({ length: 7 }).map((_, i) => (
                <div key={i} className="w-8 h-3 rounded-sm bg-accent-gold-pale" />
              ))}
        </div>
      </section>

      {/* By domain */}
      {domains.length > 0 && (
        <section className="mb-10">
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
            By domain
          </p>
          <div className="space-y-3">
            {domains.map((d) => (
              <div key={d["name"] as string} className="flex items-center justify-between">
                <span className="text-xs text-text-secondary capitalize">
                  {d["name"] as string}
                </span>
                <span className="text-[11px] text-text-dim">
                  {d["summary"] as string}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Goal momentum */}
      {goalMomentum.length > 0 && (
        <section>
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
            Goal momentum
          </p>
          <div className="space-y-3">
            {goalMomentum.map((g) => (
              <div key={g["name"] as string}>
                <p className="font-serif text-sm text-text-primary">
                  {g["name"] as string}
                </p>
                <p className="text-xs text-text-dim mt-0.5">
                  {g["summary"] as string}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      {domains.length === 0 && goalMomentum.length === 0 && consistency.length === 0 && (
        <p className="text-sm text-text-dim italic">
          Not enough data yet. Keep journaling — patterns will appear here.
        </p>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Verify the page renders**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Navigate to `/progress`. Verify:
- "Progress" heading in Fraunces
- Consistency bar shows 7 pale gold rectangles (empty state)
- Graceful empty state message when no data

- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/Progress.tsx
git commit -m "feat: Progress page — consistency, domains, goal momentum"
```

---

## Task 11: Weekly Summary page

**Files:**
- Modify: `frontend/src/pages/WeeklySummary.tsx`

- [ ] **Step 1: Rewrite WeeklySummary page**

Replace the full content of `frontend/src/pages/WeeklySummary.tsx`:

```tsx
import { useEffect, useState } from "react";
import { getLatest } from "../api/weekly-summary";
import type { WeeklySummary as WeeklySummaryType } from "../types/api";

export function WeeklySummary() {
  const [summary, setSummary] = useState<WeeklySummaryType | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    getLatest()
      .then(setSummary)
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Your week
        </h1>
        <p className="text-sm italic text-text-dim">Loading…</p>
      </div>
    );
  }

  if (error || !summary) {
    return (
      <div>
        <h1 className="font-serif text-[22px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
          Your week
        </h1>
        <p className="text-sm italic text-text-dim">
          No weekly summary available yet. Summaries generate each Sunday.
        </p>
      </div>
    );
  }

  const weekRange = formatWeekRange(summary.week_start);

  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
        {weekRange}
      </p>
      <h1 className="font-serif text-[26px] font-normal text-text-primary leading-[1.2] tracking-tight mb-8">
        Your week
      </h1>

      {/* Narrative */}
      <p className="font-serif text-[15px] text-text-secondary leading-[1.7] mb-8">
        {summary.narrative}
      </p>

      {/* Patterns */}
      {summary.patterns.length > 0 && (
        <section className="mb-8">
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
            Patterns noticed
          </p>
          <ul className="space-y-2">
            {summary.patterns.map((p, i) => (
              <li key={i} className="text-sm text-text-secondary leading-relaxed">
                {p}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Wins */}
      {summary.wins && summary.wins.length > 0 && (
        <section className="mb-8">
          <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
            Things you did
          </p>
          <ul className="space-y-2">
            {summary.wins.map((w, i) => (
              <li key={i} className="text-sm text-text-secondary leading-relaxed">
                {w}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Reflection question */}
      <section className="border-t border-border-default pt-6">
        <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-3">
          This week's question
        </p>
        <p className="font-serif text-sm text-text-primary italic leading-relaxed">
          {summary.reflection_question}
        </p>
      </section>
    </div>
  );
}

function formatWeekRange(weekStart: string): string {
  const start = new Date(weekStart);
  const end = new Date(start);
  end.setDate(end.getDate() + 6);
  const fmt = (d: Date) =>
    d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  return `${fmt(start)} – ${fmt(end)}`;
}
```

- [ ] **Step 2: Verify the page renders**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Navigate to `/weekly-summary`. Verify:
- "Your week" heading in Fraunces
- Graceful empty state when no summary exists
- Week range shows in micro text above heading

- [ ] **Step 3: Commit**

```bash
git add frontend/src/pages/WeeklySummary.tsx
git commit -m "feat: Weekly Summary page — narrative, patterns, wins, reflection"
```

---

## Task 12: Restyle Login + Register to warm palette

**Files:**
- Modify: `frontend/src/pages/Login.tsx`
- Modify: `frontend/src/pages/Register.tsx`

- [ ] **Step 1: Restyle Login page**

Replace the full content of `frontend/src/pages/Login.tsx`:

```tsx
import { useState } from "react";
import { Link } from "react-router-dom";

interface Props {
  onLogin: (email: string, password: string) => Promise<void>;
}

export function Login({ onLogin }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await onLogin(email, password);
    } catch {
      setError("Invalid email or password");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-bg-page flex items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <h1 className="font-serif text-2xl text-text-primary text-center mb-8">Jarvis</h1>
        <form onSubmit={handleSubmit} className="space-y-4">
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Email"
            required
            className="w-full px-3 py-2 bg-bg-card border border-border-default rounded-md text-sm text-text-primary placeholder:text-text-dim focus:outline-none focus:border-border-focus"
          />
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            required
            className="w-full px-3 py-2 bg-bg-card border border-border-default rounded-md text-sm text-text-primary placeholder:text-text-dim focus:outline-none focus:border-border-focus"
          />
          {error && <p className="text-xs text-accent-red">{error}</p>}
          <button
            type="submit"
            disabled={loading}
            className="w-full py-2.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
          >
            {loading ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className="text-xs text-text-dim text-center mt-6">
          No account?{" "}
          <Link to="/register" className="text-accent-gold hover:underline">
            Register
          </Link>
        </p>
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Restyle Register page**

Replace the full content of `frontend/src/pages/Register.tsx`:

```tsx
import { useState } from "react";
import { Link } from "react-router-dom";

interface Props {
  onRegister: (email: string, password: string, name: string) => Promise<void>;
}

export function Register({ onRegister }: Props) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await onRegister(email, password, name);
    } catch {
      setError("Registration failed. Try a different email.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-bg-page flex items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <h1 className="font-serif text-2xl text-text-primary text-center mb-8">Jarvis</h1>
        <form onSubmit={handleSubmit} className="space-y-4">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Your name"
            required
            className="w-full px-3 py-2 bg-bg-card border border-border-default rounded-md text-sm text-text-primary placeholder:text-text-dim focus:outline-none focus:border-border-focus"
          />
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Email"
            required
            className="w-full px-3 py-2 bg-bg-card border border-border-default rounded-md text-sm text-text-primary placeholder:text-text-dim focus:outline-none focus:border-border-focus"
          />
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            required
            minLength={6}
            className="w-full px-3 py-2 bg-bg-card border border-border-default rounded-md text-sm text-text-primary placeholder:text-text-dim focus:outline-none focus:border-border-focus"
          />
          {error && <p className="text-xs text-accent-red">{error}</p>}
          <button
            type="submit"
            disabled={loading}
            className="w-full py-2.5 bg-bg-button-primary text-text-oncard-dark text-xs font-medium rounded-md hover:bg-bg-button-primary-hover disabled:opacity-50"
          >
            {loading ? "Creating account…" : "Create account"}
          </button>
        </form>
        <p className="text-xs text-text-dim text-center mt-6">
          Already have an account?{" "}
          <Link to="/login" className="text-accent-gold hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
```

- [ ] **Step 3: Verify the pages**

Run: `cd frontend && npx tsc --noEmit && npm run dev`

Log out, verify:
- Login page: warm off-white background, gold focus rings, Fraunces logo
- Register page: same styling, 3 fields
- No blue colors anywhere

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/Login.tsx frontend/src/pages/Register.tsx
git commit -m "feat: restyle Login + Register to warm design system palette"
```

---

## Task 13: Mobile responsive layout

**Files:**
- Modify: `frontend/src/components/AppShell.tsx`
- Modify: `frontend/src/components/TopNav.tsx`
- Modify: `frontend/src/components/CompanionRail.tsx`

Per §3.4: below 768px, top nav collapses to hamburger, main goes full-width 24px padding, rail moves below content as collapsible panel.

- [ ] **Step 1: Add mobile hamburger to TopNav**

In `frontend/src/components/TopNav.tsx`, add a mobile menu state and hamburger toggle. Replace the return statement in the `TopNav` component:

```tsx
export function TopNav({ userName, onLogout, bellSlot }: Props) {
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  return (
    <header className="h-14 bg-bg-card border-b border-border-subtle px-4 md:px-8 flex items-center justify-between shrink-0">
      <div className="flex items-center gap-6">
        <span className="font-serif text-sm font-medium tracking-tight text-text-primary">
          Jarvis
        </span>

        {/* Desktop nav */}
        <nav className="hidden md:flex items-center gap-4">
          {VERBS.map((verb) => (
            <VerbDropdown
              key={verb.label}
              label={verb.label}
              defaultPath={verb.defaultPath}
              items={verb.items}
              isActive={verb.matchPaths.some((p) =>
                p === "/" ? location.pathname === "/" : location.pathname.startsWith(p),
              )}
            />
          ))}
        </nav>

        {/* Mobile hamburger */}
        <button
          onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
          className="md:hidden text-text-muted"
          aria-label="Menu"
        >
          <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5" />
          </svg>
        </button>
      </div>

      <div className="flex items-center gap-4">
        {bellSlot}
        <div className="relative group hidden md:block">
          <button className="text-[11px] text-text-muted hover:text-text-primary">
            {userName} ▾
          </button>
          <div className="hidden group-hover:block absolute right-0 top-full mt-1 bg-bg-card border border-border-default rounded-md shadow-floating py-1 min-w-[120px] z-50">
            <button
              onClick={onLogout}
              className="block w-full text-left px-3 py-1.5 text-xs text-text-secondary hover:bg-bg-chip"
            >
              Log out
            </button>
          </div>
        </div>
      </div>

      {/* Mobile menu dropdown */}
      {mobileMenuOpen && (
        <div className="md:hidden absolute top-14 left-0 right-0 bg-bg-card border-b border-border-default z-50 px-4 py-3 space-y-2">
          {VERBS.map((verb) => (
            <Link
              key={verb.defaultPath}
              to={verb.defaultPath}
              onClick={() => setMobileMenuOpen(false)}
              className="block text-sm text-text-secondary py-1"
            >
              {verb.label}
            </Link>
          ))}
          <button
            onClick={() => { onLogout(); setMobileMenuOpen(false); }}
            className="block text-sm text-text-muted py-1"
          >
            Log out
          </button>
        </div>
      )}
    </header>
  );
}
```

Add these imports at the top of the file:

```tsx
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
```

- [ ] **Step 2: Make AppShell responsive**

In `frontend/src/components/AppShell.tsx`, update the layout to stack on mobile:

```tsx
export function AppShell({ userName, onLogout }: Props) {
  return (
    <div className="min-h-screen bg-bg-page flex flex-col">
      <TopNav
        userName={userName}
        onLogout={onLogout}
        bellSlot={<BellDropdown />}
      />
      <div className="flex flex-col md:flex-row flex-1">
        <main className="flex-1 flex justify-center">
          <div className="w-full max-w-[640px] px-6 py-8 md:px-12 md:py-10">
            <Outlet />
          </div>
        </main>
        <CompanionRail />
      </div>
    </div>
  );
}
```

- [ ] **Step 3: Make CompanionRail responsive**

In `frontend/src/components/CompanionRail.tsx`, the rail should move below content on mobile with a collapsible header. Replace the outer `<aside>` with responsive classes:

Change the non-collapsed return in `CompanionRail` to:

```tsx
  return (
    <aside className="w-full md:w-[260px] shrink-0 border-t md:border-t-0 md:border-l border-border-subtle bg-bg-rail md:min-h-[calc(100vh-56px)] flex flex-col">
      {/* Mobile header */}
      <button
        onClick={toggleCollapse}
        className="md:hidden px-6 py-3 text-left text-xs text-text-dim"
      >
        Jarvis notices — tap to {isCollapsed ? "expand" : "collapse"}
      </button>

      <div className={`${isCollapsed ? "hidden md:flex" : "flex"} flex-1 flex-col`}>
        <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
          {editing ? (
            <RailEditMode
              enabledWidgets={visibleWidgets}
              availableWidgets={availableWidgets}
              onReorder={(widgets) => update({ enabled_widgets: widgets })}
              onRemove={(id) => {
                const next = (settings?.enabled_widgets ?? []).filter((w) => w !== id);
                update({ enabled_widgets: next });
              }}
              onAdd={(id) => {
                const next = [...(settings?.enabled_widgets ?? []), id];
                update({ enabled_widgets: next });
              }}
              onDone={() => setEditing(false)}
            />
          ) : (
            visibleWidgets.map((id) => <RailWidget key={id} widgetId={id} />)
          )}
        </div>
        <div className="px-6 py-4 border-t border-border-subtle">
          {!editing && (
            <button
              onClick={() => setEditing(true)}
              className="text-xs text-text-dim hover:text-text-primary flex items-center gap-1"
            >
              <span>⚙</span> Manage widgets
            </button>
          )}
        </div>
      </div>
    </aside>
  );
```

- [ ] **Step 4: Verify responsive behavior**

Run: `cd frontend && npm run dev`

Open http://localhost:5173. Resize browser below 768px. Verify:
- Top nav shows hamburger instead of verb nav
- Main content is full-width with 24px padding
- Rail appears below content with "Jarvis notices" header
- Tapping header toggles rail visibility

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/TopNav.tsx frontend/src/components/AppShell.tsx frontend/src/components/CompanionRail.tsx
git commit -m "feat: mobile responsive layout — hamburger nav, stacked rail"
```

---

## Task 14: Widget components (10 widgets)

**Files:**
- Create: `frontend/src/widgets/Yesterday.tsx`
- Create: `frontend/src/widgets/OpenLoops.tsx`
- Create: `frontend/src/widgets/Patterns.tsx`
- Create: `frontend/src/widgets/BodyToday.tsx`
- Create: `frontend/src/widgets/OpenGoals.tsx`
- Create: `frontend/src/widgets/Momentum.tsx`
- Create: `frontend/src/widgets/Streak.tsx`
- Create: `frontend/src/widgets/WeekQuestion.tsx`
- Create: `frontend/src/widgets/RelatedEntry.tsx`
- Create: `frontend/src/widgets/JarvisMemory.tsx`
- Modify: `frontend/src/components/RailWidget.tsx`

Each widget is a small component that receives its data and renders it. The `RailWidget` wrapper fetches data and dispatches to the correct widget component.

- [ ] **Step 1: Create all 10 widget components**

Create `frontend/src/widgets/Yesterday.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function Yesterday({ data }: Props) {
  const text = data["text"] as string | undefined;
  if (!text) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <p className="font-serif text-[11px] italic text-text-secondary leading-[1.55]">
      "{text}"
    </p>
  );
}
```

Create `frontend/src/widgets/OpenLoops.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function OpenLoops({ data }: Props) {
  const items = data["items"] as string[] | undefined;
  if (!items || items.length === 0) return <p className="text-text-dim italic text-xs">No open loops</p>;
  return (
    <ul className="space-y-1.5">
      {items.map((item, i) => (
        <li key={i} className="text-xs text-text-secondary leading-relaxed">
          {item}
        </li>
      ))}
    </ul>
  );
}
```

Create `frontend/src/widgets/Patterns.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function Patterns({ data }: Props) {
  const items = data["items"] as string[] | undefined;
  if (!items || items.length === 0) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <ul className="space-y-1.5">
      {items.map((item, i) => (
        <li key={i} className="text-xs text-text-secondary leading-relaxed">
          {item}
        </li>
      ))}
    </ul>
  );
}
```

Create `frontend/src/widgets/BodyToday.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function BodyToday({ data }: Props) {
  const entries = data["entries"] as Array<{ label: string; value: string }> | undefined;
  if (!entries || entries.length === 0) return <p className="text-text-dim italic text-xs">Nothing logged yet</p>;
  return (
    <div className="space-y-1">
      {entries.map((e) => (
        <div key={e.label} className="flex justify-between text-xs">
          <span className="text-text-muted">{e.label}</span>
          <span className="text-text-secondary">{e.value}</span>
        </div>
      ))}
    </div>
  );
}
```

Create `frontend/src/widgets/OpenGoals.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function OpenGoals({ data }: Props) {
  const goals = data["goals"] as Array<{ name: string; summary: string }> | undefined;
  if (!goals || goals.length === 0) return <p className="text-text-dim italic text-xs">No active goals</p>;
  return (
    <div className="space-y-2">
      {goals.map((g) => (
        <div key={g.name}>
          <p className="text-xs text-text-primary font-medium">{g.name}</p>
          <p className="text-[11px] text-text-dim">{g.summary}</p>
        </div>
      ))}
    </div>
  );
}
```

Create `frontend/src/widgets/Momentum.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function Momentum({ data }: Props) {
  const goals = data["goals"] as Array<{ name: string; summary: string }> | undefined;
  if (!goals || goals.length === 0) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <div className="space-y-2">
      {goals.map((g) => (
        <div key={g.name}>
          <p className="text-xs text-text-primary">{g.name}</p>
          <p className="text-[11px] text-text-dim">{g.summary}</p>
        </div>
      ))}
    </div>
  );
}
```

Create `frontend/src/widgets/Streak.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function Streak({ data }: Props) {
  const text = data["text"] as string | undefined;
  if (!text) return <p className="text-text-dim italic text-xs">—</p>;
  return <p className="text-xs text-text-secondary">{text}</p>;
}
```

Create `frontend/src/widgets/WeekQuestion.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function WeekQuestion({ data }: Props) {
  const question = data["question"] as string | undefined;
  if (!question) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <p className="font-serif text-xs italic text-text-secondary leading-relaxed">
      {question}
    </p>
  );
}
```

Create `frontend/src/widgets/RelatedEntry.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function RelatedEntry({ data }: Props) {
  const text = data["text"] as string | undefined;
  const entryDate = data["date"] as string | undefined;
  if (!text) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <div>
      {entryDate && <p className="text-[9px] text-text-dim mb-1">{entryDate}</p>}
      <p className="font-serif text-[11px] italic text-text-secondary leading-[1.55]">
        "{text}"
      </p>
    </div>
  );
}
```

Create `frontend/src/widgets/JarvisMemory.tsx`:

```tsx
interface Props {
  data: Record<string, unknown>;
}

export function JarvisMemory({ data }: Props) {
  const items = data["items"] as string[] | undefined;
  if (!items || items.length === 0) return <p className="text-text-dim italic text-xs">—</p>;
  return (
    <ul className="space-y-1">
      {items.map((item, i) => (
        <li key={i} className="text-xs text-text-secondary leading-relaxed">
          {item}
        </li>
      ))}
    </ul>
  );
}
```

- [ ] **Step 2: Update RailWidget to dispatch to widget components**

Replace the full content of `frontend/src/components/RailWidget.tsx`:

```tsx
import { useEffect, useState } from "react";
import { getWidgetData } from "../api/widgets";
import { BodyToday } from "../widgets/BodyToday";
import { JarvisMemory } from "../widgets/JarvisMemory";
import { Momentum } from "../widgets/Momentum";
import { OpenGoals } from "../widgets/OpenGoals";
import { OpenLoops } from "../widgets/OpenLoops";
import { Patterns } from "../widgets/Patterns";
import { RelatedEntry } from "../widgets/RelatedEntry";
import { Streak } from "../widgets/Streak";
import { WeekQuestion } from "../widgets/WeekQuestion";
import { Yesterday } from "../widgets/Yesterday";
import { getWidgetDef } from "../widgets/registry";

const WIDGET_COMPONENTS: Record<string, React.ComponentType<{ data: Record<string, unknown> }>> = {
  yesterday: Yesterday,
  open_loops: OpenLoops,
  patterns: Patterns,
  body_today: BodyToday,
  open_goals: OpenGoals,
  momentum: Momentum,
  streak: Streak,
  week_question: WeekQuestion,
  related_entry: RelatedEntry,
  jarvis_memory: JarvisMemory,
};

interface Props {
  widgetId: string;
}

export function RailWidget({ widgetId }: Props) {
  const def = getWidgetDef(widgetId);
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    getWidgetData(widgetId)
      .then((res) => setData(res.data))
      .catch(() => setError(true));
  }, [widgetId]);

  if (!def) return null;

  const Component = WIDGET_COMPONENTS[widgetId];

  return (
    <div>
      <p className="text-[9px] uppercase tracking-[0.1em] text-text-dim mb-2">
        {def.name}
      </p>
      <div>
        {error && <span className="text-text-dim italic text-xs">—</span>}
        {!error && !data && <span className="text-text-dim text-xs">…</span>}
        {!error && data && Component && <Component data={data} />}
      </div>
    </div>
  );
}
```

- [ ] **Step 3: Verify TypeScript compiles**

Run: `cd frontend && npx tsc --noEmit`

Expected: No type errors.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/widgets/ frontend/src/components/RailWidget.tsx
git commit -m "feat: 10 rail widget components with typed rendering"
```

---

## Task 15: Keyboard shortcuts + accessibility

**Files:**
- Modify: `frontend/src/components/BellDropdown.tsx`
- Modify: `frontend/src/components/BellCard.tsx`
- Modify: `frontend/src/components/RailEditMode.tsx`

Per §14: focus trapping in bell dropdown, Enter/Space activate buttons, Escape dismisses, arrow keys for widget reorder.

- [ ] **Step 1: Add focus trap to BellDropdown**

In `frontend/src/components/BellDropdown.tsx`, add a focus trap when the dropdown is open. Add after the existing `useEffect` hooks:

```tsx
  useEffect(() => {
    if (!open || !ref.current) return;
    const focusable = ref.current.querySelectorAll<HTMLElement>(
      'button, [href], input, [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length > 0) focusable[0].focus();
  }, [open, suggestions]);
```

- [ ] **Step 2: Add keyboard handling to BellCard**

In `frontend/src/components/BellCard.tsx`, wrap the card in a focusable div and handle Enter/Escape:

Add to the outer `<div>` of the card:

```tsx
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter") onApprove();
        if (e.key === "Escape") onDismiss();
      }}
      role="article"
      aria-label={`${suggestion.type}: ${suggestion.body_text}`}
```

- [ ] **Step 3: Add keyboard reorder to RailEditMode**

In `frontend/src/components/RailEditMode.tsx`, add `aria-grabbed` and keyboard handlers to each enabled widget row:

Replace the drag handle + arrows section in the widget row with:

```tsx
              <div className="flex items-center gap-2">
                <span className="text-text-disabled" aria-hidden="true">⋮⋮</span>
                <span className="text-xs text-text-secondary" aria-label={`${def.name}, position ${i + 1} of ${enabledWidgets.length}`}>
                  {def.name}
                </span>
              </div>
```

And add to the wrapper div:

```tsx
              tabIndex={0}
              role="listitem"
              aria-grabbed={false}
              onKeyDown={(e) => {
                if (e.key === "ArrowUp") { e.preventDefault(); moveUp(i); }
                if (e.key === "ArrowDown") { e.preventDefault(); moveDown(i); }
              }}
```

- [ ] **Step 4: Verify keyboard navigation**

Run: `cd frontend && npm run dev`

Open http://localhost:5173. Verify:
- Tab through top nav items, bell, user menu
- Gold focus ring (2px) appears on focused elements
- Open bell → focus moves into dropdown
- Escape closes bell dropdown
- In rail edit mode: arrow keys reorder widgets

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/BellDropdown.tsx frontend/src/components/BellCard.tsx frontend/src/components/RailEditMode.tsx
git commit -m "feat: keyboard accessibility — focus trapping, Enter/Escape, arrow reorder"
```

---

## Task 16: Final cleanup — remove dead code, verify build

**Files:**
- Remove: `frontend/src/layouts/` (directory, if not already removed)

- [ ] **Step 1: Clean up any dead imports**

Search for any remaining references to `AppLayout`, `Dashboard`, or old color classes:

```bash
cd frontend && grep -rn "AppLayout\|Dashboard\|blue-50\|blue-700\|gray-50\|gray-200\|gray-600\|gray-900" src/
```

Fix any remaining references.

- [ ] **Step 2: Run full TypeScript check**

Run: `cd frontend && npx tsc --noEmit`

Expected: No errors.

- [ ] **Step 3: Run the build**

Run: `cd frontend && npm run build`

Expected: Build succeeds with no errors.

- [ ] **Step 4: Run existing tests**

Run: `cd frontend && npm test -- --run`

Expected: All tests pass (or update tests that reference removed components).

- [ ] **Step 5: Visual verification in browser**

Run: `cd frontend && npm run dev`

Walk through every page and verify against the spec:
- **Login/Register**: Warm palette, Fraunces logo, gold focus rings, no blue
- **Today (/)**: Date eyebrow, greeting, narration, affirmation, question, CTAs, tending block
- **Journal (/journal)**: Date, "How was today?", textarea (Fraunces), autosave, extract button
- **Goals (/goals)**: Goal cards, "+ New goal" creation flow
- **Progress (/progress)**: Consistency bars, domain summary, goal momentum
- **Weekly Summary (/weekly-summary)**: Narrative, patterns, wins, reflection question
- **Rail (all pages)**: Widgets render, "Manage widgets" opens edit mode, reorder/add/remove works
- **Bell**: Count badge, dropdown with cards, inline edit, approve/dismiss
- **Mobile (<768px)**: Hamburger nav, stacked rail, full-width content
- **Keyboard**: Tab navigation, focus rings, Escape closes dropdowns

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "chore: Phase 2 frontend cleanup — remove dead code, verify build"
```
