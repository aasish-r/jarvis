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
      "yesterday",
      "open_loops",
      "body_today",
      "open_goals",
      "week_question",
      "jarvis_memory",
      "wellbeing_today",
    ],
    defaultRailWidgets: ["yesterday", "body_today", "week_question"],
  },
  journal: {
    id: "journal",
    supportedWidgets: [
      "yesterday",
      "open_loops",
      "patterns",
      "week_question",
      "related_entry",
      "wellbeing_today",
    ],
    defaultRailWidgets: [
      "yesterday",
      "open_loops",
      "patterns",
      "week_question",
      "wellbeing_today",
    ],
  },
  learnings: {
    id: "learnings",
    supportedWidgets: [],
    defaultRailWidgets: [],
  },
  goals: {
    id: "goals",
    supportedWidgets: [
      "open_loops",
      "open_goals",
      "momentum",
      "related_entry",
      "jarvis_memory",
    ],
    defaultRailWidgets: [
      "open_goals",
      "momentum",
      "related_entry",
      "jarvis_memory",
    ],
  },
  progress: {
    id: "progress",
    supportedWidgets: [
      "patterns",
      "body_today",
      "open_goals",
      "momentum",
      "streak",
      "wellbeing_today",
    ],
    defaultRailWidgets: ["patterns", "momentum", "streak"],
  },
  weekly_summary: {
    id: "weekly_summary",
    supportedWidgets: ["related_entry", "jarvis_memory", "week_question"],
    defaultRailWidgets: ["related_entry", "jarvis_memory", "week_question"],
  },
  tasks: {
    id: "tasks",
    supportedWidgets: [
      "task_backlog_peek",
      "task_patterns",
      "open_loops",
      "open_goals",
      "momentum",
    ],
    defaultRailWidgets: [],
  },
  settings: {
    id: "settings",
    supportedWidgets: [],
    defaultRailWidgets: [],
  },
  fitness: {
    id: "fitness",
    supportedWidgets: [
      "jarvis_notices",
      "cheat_budget",
      "fitness_milestones",
      "open_goals",
      "body_today",
    ],
    defaultRailWidgets: [
      "jarvis_notices",
      "cheat_budget",
      "fitness_milestones",
    ],
  },
  planner: {
    id: "planner",
    supportedWidgets: [],
    defaultRailWidgets: [],
  },
  mental_health: {
    id: "mental_health",
    supportedWidgets: ["wellbeing_today", "open_goals", "jarvis_memory"],
    defaultRailWidgets: ["wellbeing_today", "open_goals"],
  },
  whole_health: {
    id: "whole_health",
    supportedWidgets: [],
    defaultRailWidgets: [],
  },
};
