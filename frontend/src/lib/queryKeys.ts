import type { QueryKey } from "@tanstack/react-query";
import type { TaskFilter } from "../types/tasks";

/**
 * Typed query-key factories: the single source of truth for the shape of every
 * React Query key.
 *
 * Each entry mirrors one resource in `lib/effects.ts`, so an effect token and
 * the keys it invalidates can never drift apart. A resource that owns a single
 * key family is itself a factory (`queryKeys.dayPlan(date)`); a resource that
 * owns several is a namespace of factories (`queryKeys.tasks.backlog()`).
 * Call a factory without its identity to get the namespace key used for
 * whole-resource invalidation.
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
  },

  goals: (): QueryKey => ["goals"] as const,

  notes: {
    list: (filters?: Record<string, unknown>): QueryKey =>
      filters ? (["notes", filters] as const) : (["notes"] as const),
    lists: (): QueryKey => ["noteLists"] as const,
    tags: (): QueryKey => ["noteTags"] as const,
  },

  progress: {
    transformationCalendar: (goalId?: string, month?: IsoDate): QueryKey => {
      if (!goalId) return ["progress", "transformation-calendar"] as const;
      if (!month)
        return ["progress", "transformation-calendar", goalId] as const;
      return ["progress", "transformation-calendar", goalId, month] as const;
    },
  },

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
    planning: (journalDate?: IsoDate): QueryKey =>
      journalDate
        ? (["planningSuggestions", journalDate] as const)
        : (["planningSuggestions"] as const),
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
    timeline: (userId: string, filters?: Record<string, unknown>): QueryKey =>
      ["health", "timeline", userId, filters] as const,
    issues: (
      domain: string,
      filters: Record<string, unknown>,
      userId: string,
    ): QueryKey => ["health", "issues", domain, filters, userId] as const,
    connect: (): QueryKey => ["health-connect"] as const,
    cycleRail: (userId: string, from: IsoDate, to: IsoDate): QueryKey =>
      ["health-connect", "rail", userId, from, to] as const,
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

  profile: (): QueryKey => ["profile"] as const,

  learnings: {
    list: (): QueryKey => ["learnings"] as const,
    active: (): QueryKey => ["learnings", "active"] as const,
    detail: (id?: string): QueryKey =>
      id ? (["learning", id] as const) : (["learning"] as const),
  },

  guidelines: (): QueryKey => ["guidelines", "active"] as const,

  limitations: (): QueryKey => ["limitations", "open"] as const,

  mental: {
    all: (): QueryKey => ["mental"] as const,
    focusDashboard: (date: IsoDate): QueryKey =>
      ["mental", "focus-dashboard", date] as const,
    focusOverview: (date: IsoDate, weeks = 2): QueryKey =>
      ["mental", "focus-overview", date, weeks] as const,
  },
} as const;

export type QueryKeys = typeof queryKeys;
