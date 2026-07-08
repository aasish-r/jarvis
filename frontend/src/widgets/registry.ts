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
  {
    id: "task_backlog_peek",
    name: "Backlog",
    description: "Unscheduled + overdue tasks at a glance",
    compatiblePages: ["tasks"],
    defaultPriority: 11,
  },
  {
    id: "task_patterns",
    name: "Task patterns",
    description: "When you complete tasks, what gets deferred",
    compatiblePages: ["tasks"],
    defaultPriority: 12,
  },
  {
    id: "jarvis_notices",
    name: "Jarvis notices",
    description: "Deterministic encouragement based on today's data",
    compatiblePages: ["fitness"],
    defaultPriority: 13,
  },
  {
    id: "cheat_budget",
    name: "Cheat budget",
    description: "Cheat meals + skipped workouts this week",
    compatiblePages: ["fitness"],
    defaultPriority: 14,
  },
  {
    id: "fitness_milestones",
    name: "Milestones",
    description: "Recent fitness milestones",
    compatiblePages: ["fitness"],
    defaultPriority: 15,
  },
  {
    id: "wellbeing_today",
    name: "Browser attention",
    description: "Time spent on attention-risk sites today",
    compatiblePages: ["today", "progress", "journal", "mental_health"],
    defaultPriority: 16,
  },
];

export function getWidgetDef(id: string): WidgetDef | undefined {
  return WIDGET_CATALOG.find((w) => w.id === id);
}
