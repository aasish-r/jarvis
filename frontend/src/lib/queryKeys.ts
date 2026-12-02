import type { QueryKey } from "@tanstack/react-query";
import type { NoteFilters } from "../types/notes";
import type { TaskFilter } from "../types/tasks";

/**
 * Typed query-key factories: the single source of truth for the shape of every
 * React Query key.
 *
 * Most entries mirror one resource in `lib/effects.ts`, so an effect token and
 * the keys it invalidates can never drift apart. A resource that owns a single
 * key family is itself a factory (`queryKeys.dayPlan(date)`); a resource that
 * owns several is a namespace of factories (`queryKeys.tasks.backlog()`).
 * Call a factory without its identity to get the namespace key used for
 * whole-resource invalidation.
 *
 * A few entries are not resources in their own right: a sub-family owned by a
 * resource (`queryKeys.goalProgress`, covered by `progress`) or a client-owned
 * key with no server resource (`queryKeys.foods.search`).
 *
 * Framework-light on purpose: keys are plain readonly tuples typed as
 * `QueryKey`, so this module can be consumed by effects, hooks, and tests
 * alike.
 */
type IsoDate = string;

export const queryKeys = {
  dayPlan: (date?: IsoDate): QueryKey =>
    date ? (["dayPlan", date] as const) : (["dayPlan"] as const),

  momentum: (date?: IsoDate): QueryKey =>
    date ? (["momentum", date] as const) : (["momentum"] as const),

  tasks: {
    weekTasks: (weekStart?: IsoDate, filter?: TaskFilter): QueryKey =>
      weekStart
        ? filter
          ? (["weekTasks", weekStart, filter] as const)
          : (["weekTasks", weekStart] as const)
        : (["weekTasks"] as const),
    backlog: (): QueryKey => ["backlog"] as const,
    openTasks: (): QueryKey => ["openTasks"] as const,
    insights: (weekStart?: IsoDate): QueryKey =>
      weekStart ? (["insights", weekStart] as const) : (["insights"] as const),
    board: (filter?: TaskFilter): QueryKey =>
      filter ? (["board", filter] as const) : (["board"] as const),
    // The whiteboard read for one user-local day. The bare key is the whole
    // family, invalidated by the `tasks` effect on every task write.
    whiteboard: (date?: IsoDate): QueryKey =>
      date
        ? (["tasks", "whiteboard", date] as const)
        : (["tasks", "whiteboard"] as const),
    // Completed tasks for one day. A null date is the disabled initial state
    // (see `ProgressCalendar`); an omitted date is the whole family, used by
    // the `tasks` effect to invalidate every day at once.
    completedByDate: (date?: IsoDate | null): QueryKey =>
      date === undefined ? (["tasks"] as const) : (["tasks", date] as const),
    // One task's full record for the detail editor. The bare form is the whole
    // family, invalidated by the `tasks` effect on every task write.
    detail: (id?: string): QueryKey =>
      id ? (["tasks", "detail", id] as const) : (["tasks", "detail"] as const),
    // The active quota cards for one period (the Tasks week summary). The bare
    // form is the whole family, invalidated by the `tasks` effect on every
    // write — a quota log is an ordinary task create, so logging refreshes it.
    quotas: (date?: IsoDate): QueryKey =>
      date
        ? (["tasks", "quotas", date] as const)
        : (["tasks", "quotas"] as const),
  },

  goals: (): QueryKey => ["goals"] as const,

  // Money (#325). Every key lives under the bare `["finance"]` family, so the
  // single `finance` effect token reconciles the whole ledger surface.
  finance: {
    all: (): QueryKey => ["finance"] as const,
    overview: (): QueryKey => ["finance", "overview"] as const,
    accounts: (): QueryKey => ["finance", "accounts"] as const,
    heads: (): QueryKey => ["finance", "heads"] as const,
    bills: (): QueryKey => ["finance", "bills"] as const,
    suggestedBills: (): QueryKey => ["finance", "suggested-bills"] as const,
    settings: (): QueryKey => ["finance", "settings"] as const,
    loans: (): QueryKey => ["finance", "loans"] as const,
    holdings: (): QueryKey => ["finance", "holdings"] as const,
    transactions: (filters?: Record<string, unknown>): QueryKey =>
      filters
        ? (["finance", "transactions", filters] as const)
        : (["finance", "transactions"] as const),
    // Under `["finance"]`, so the one finance effect refetches the chart too.
    trends: (filters?: Record<string, unknown>): QueryKey =>
      filters
        ? (["finance", "trends", filters] as const)
        : (["finance", "trends"] as const),
    taskBudget: (taskId?: string): QueryKey =>
      taskId
        ? (["finance", "task-budget", taskId] as const)
        : (["finance", "task-budget"] as const),
    // The email revamp (#350) keeps every read under the bare `finance` family,
    // so the one finance effect reconciles the feed, the month, evidence,
    // payee rules and the Gmail connection with the ledger.
    month: (month?: string): QueryKey =>
      month
        ? (["finance", "month", month] as const)
        : (["finance", "month"] as const),
    // The paged feed caches pages, so it never shares a key with a plain list.
    feed: (filters?: Record<string, unknown>): QueryKey =>
      filters
        ? (["finance", "transactions", "feed", filters] as const)
        : (["finance", "transactions", "feed"] as const),
    evidence: (transactionId?: string): QueryKey =>
      transactionId
        ? (["finance", "evidence", transactionId] as const)
        : (["finance", "evidence"] as const),
    valueLink: (transactionId?: string): QueryKey =>
      transactionId
        ? (["finance", "value-link", transactionId] as const)
        : (["finance", "value-link"] as const),
    rules: (): QueryKey => ["finance", "rules"] as const,
    gmail: (): QueryKey => ["finance", "gmail"] as const,
  },

  notes: {
    list: (filters?: NoteFilters): QueryKey =>
      filters ? (["notes", filters] as const) : (["notes"] as const),
    lists: (): QueryKey => ["noteLists"] as const,
    tags: (): QueryKey => ["noteTags"] as const,
  },

  progress: {
    // `undefined` means "no identity" (the whole family, for effects); a null
    // goal is the disabled initial state `Progress` renders before goals load,
    // and must keep its own key so cache identity is unchanged.
    transformationCalendar: (
      goalId?: string | null,
      month?: IsoDate,
    ): QueryKey => {
      if (goalId === undefined)
        return ["progress", "transformation-calendar"] as const;
      if (!month)
        return ["progress", "transformation-calendar", goalId] as const;
      return ["progress", "transformation-calendar", goalId, month] as const;
    },
    // The Goals page's History + Progress notes read (#554): one key per goal
    // and visible month (`YYYY-MM`). No identity is the whole family, which the
    // `tasks`, `goals` and `progress` effects invalidate.
    goalHistory: (goalId?: string, month?: IsoDate): QueryKey => {
      if (goalId === undefined) return ["progress", "goal-history"] as const;
      if (!month) return ["progress", "goal-history", goalId] as const;
      return ["progress", "goal-history", goalId, month] as const;
    },
  },

  // Goal-progress notes: fetched per goal, filtered to a day. Declared stale by
  // the `progress` resource (see `goals/progress_service.py`), not `goals`.
  goalProgress: (date?: IsoDate | null, goalIds?: string[]): QueryKey =>
    date === undefined || goalIds === undefined
      ? (["goal-progress"] as const)
      : (["goal-progress", date, goalIds] as const),

  // One goal's progress notes (the goal detail dialog). Sits under the
  // `["goal-progress"]` prefix so the `progress`/`goals` Effects refresh it.
  goalProgressForGoal: (goalId: string): QueryKey =>
    ["goal-progress", "goal", goalId] as const,

  fitness: {
    all: (): QueryKey => ["fitness"] as const,
    weight: (window: string): QueryKey =>
      ["fitness", "weight", window] as const,
    deficit: (window: string): QueryKey =>
      ["fitness", "deficit", window] as const,
    meals: (date: IsoDate): QueryKey => ["fitness", "meals", date] as const,
    days: (from: IsoDate, to: IsoDate): QueryKey =>
      ["fitness", "days", from, to] as const,
    kcal: (window: string): QueryKey => ["fitness", "kcal", window] as const,
    milestones: (limit: number): QueryKey =>
      ["fitness", "milestones", limit] as const,
    dashboard: (date: IsoDate): QueryKey =>
      ["fitness", "dashboard", date] as const,
    heatmap: (weeks: number): QueryKey =>
      ["fitness", "heatmap", weeks] as const,
  },

  suggestions: {
    list: (): QueryKey => ["suggestions"] as const,
    count: (): QueryKey => ["suggestionsCount"] as const,
    // `undefined` is the whole family (for effects); a null journal date is the
    // disabled initial state, which keeps its own key.
    planning: (journalDate?: IsoDate | null): QueryKey =>
      journalDate === undefined
        ? (["planningSuggestions"] as const)
        : (["planningSuggestions", journalDate] as const),
  },

  journal: {
    reflections: (date?: IsoDate): QueryKey =>
      date
        ? (["journal-reflections", date] as const)
        : (["journal-reflections"] as const),
    weeklySummaries: (): QueryKey => ["weekly-summary", "history"] as const,
    monthlyReflections: (): QueryKey =>
      ["monthly-reflections", "history"] as const,
    entryDates: (from?: IsoDate, to?: IsoDate): QueryKey =>
      from ? (["entryDates", from, to] as const) : (["entryDates"] as const),
  },

  conversation: (): QueryKey => ["conversation"] as const,

  health: {
    all: (): QueryKey => ["health"] as const,
    // `userId` is undefined for the owner's own record, so it is part of the
    // key as-is (see `useHealthApi`).
    timeline: (
      userId: string | undefined,
      filters?: Record<string, unknown>,
    ): QueryKey => ["health", "timeline", userId, filters] as const,
    issues: (
      domain: string,
      filters: Record<string, unknown>,
      userId: string | undefined,
    ): QueryKey => ["health", "issues", domain, filters, userId] as const,
    // The Health page read model (#555). Every write that can change a card
    // (fitness, nutrition, sleep, goals, settings, health) invalidates it.
    page: (userId?: string): QueryKey =>
      userId === undefined
        ? (["health", "page"] as const)
        : (["health", "page", userId] as const),
    connect: (): QueryKey => ["health-connect"] as const,
    cycleRail: (
      userId: string | undefined,
      from: IsoDate,
      to: IsoDate,
    ): QueryKey => ["health-connect", "rail", userId, from, to] as const,
  },

  wellbeing: {
    all: (): QueryKey => ["wellbeing"] as const,
    devices: (): QueryKey => ["wellbeing", "devices"] as const,
    domains: (): QueryKey => ["wellbeing", "domains"] as const,
  },

  notifications: {
    inbox: (): QueryKey => ["notificationInbox"] as const,
    channels: (): QueryKey => ["notifications", "channels"] as const,
  },

  gcal: {
    all: (): QueryKey => ["gcal"] as const,
    calendars: (): QueryKey => ["gcal", "calendars"] as const,
    connection: (): QueryKey => ["gcal", "connection"] as const,
  },

  settings: (): QueryKey => ["settings"] as const,

  profiles: (): QueryKey => ["profiles"] as const,

  // Food-catalog search. Client-side search cache only; the server's food
  // writes declare `fitness`, so this family has no effect resource.
  foods: {
    search: (query: string, limit: number): QueryKey =>
      ["foods", "search", query, limit] as const,
  },

  // The Assistant's remembered facts. The read carries `total` and the
  // `enabled` pause switch alongside the rows.
  memories: (): QueryKey => ["memories"] as const,

  mental: {
    all: (): QueryKey => ["mental"] as const,
    focusDashboard: (date: IsoDate): QueryKey =>
      ["mental", "focus-dashboard", date] as const,
    focusOverview: (date: IsoDate, weeks = 2): QueryKey =>
      ["mental", "focus-overview", date, weeks] as const,
  },

  // Coaching reads (#182, #186, #188, #199). Every key carries the day or week
  // it was computed for, so a stale day can never render as today.
  coaching: {
    dayLine: (date?: IsoDate): QueryKey =>
      date
        ? (["coaching", "day-line", date] as const)
        : (["coaching", "day-line"] as const),
    planVsActual: (date?: IsoDate): QueryKey =>
      date
        ? (["coaching", "plan-vs-actual", date] as const)
        : (["coaching", "plan-vs-actual"] as const),
    digest: (date?: IsoDate): QueryKey =>
      date
        ? (["coaching", "digest", date] as const)
        : (["coaching", "digest"] as const),
    weeklyReview: (weekStart?: IsoDate): QueryKey =>
      weekStart
        ? (["coaching", "review", weekStart] as const)
        : (["coaching", "review"] as const),
    deviceToday: (): QueryKey => ["coaching", "device-today"] as const,
    preferences: (): QueryKey => ["coaching", "preferences"] as const,
  },
} as const;

export type QueryKeys = typeof queryKeys;
