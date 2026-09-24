import type { LifeArea } from "./api";

export interface TaskResponse {
  id: string;
  user_id: string;
  reference_number: number;
  title: string;
  description: string | null;
  priority: number;
  status: string;
  due_date: string | null;
  goal_id: string | null;
  life_area?: LifeArea;
  source_id: string | null;
  ai_reasoning: string | null;
  estimated_minutes: number | null;
  effort_level: string | null;
  effort_category: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  completed_at: string | null;
  deferred_count: number;
  sort_rank: number;
  comment_count: number;
  created_at: string;
  updated_at: string;
}

/**
 * The narrowing predicate shared by every task read. v1 carries priority only;
 * ticket #105 extends the same value with life area, goal, and due windows.
 */
export interface TaskFilter {
  /** Exact priority: 1 (highest) through 5 (lowest). */
  priority?: number;
}

/**
 * A task read's payload plus the count for that view before the priority
 * filter, read from the `X-Total-Count` response header.
 */
export interface TaskListResult<T> {
  data: T;
  /** Null when the server omits the header, so callers fall back to the shown count. */
  total: number | null;
}

export interface TaskCreate {
  title: string;
  description?: string;
  priority?: number;
  due_date?: string;
  goal_id?: string;
  life_area?: LifeArea;
  estimated_minutes?: number;
  effort_level?: string;
  effort_category?: string;
  scheduled_date?: string;
  scheduled_time?: string;
}

export type TaskUpdate = Partial<TaskResponse>;

export interface TaskEvent {
  id: string;
  task_id: string;
  from_status: string;
  to_status: string;
  reason: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ParsedTaskResponse {
  title: string;
  description: string | null;
  priority: number;
  due_date: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  estimated_minutes: number | null;
  effort_level: string | null;
  effort_category: string | null;
  goal_id: string | null;
  life_area?: LifeArea;
  ai_reasoning: string | null;
}

export interface ArrangementItem {
  task_id: string;
  suggested_date: string;
  suggested_time: string | null;
  reasoning: string;
}

export interface PlanWeekResponse {
  week_summary: string;
  arrangements: ArrangementItem[];
}

export interface TaskInsight {
  type: string;
  severity: string;
  message: string;
  detail: string | null;
  task_id: string | null;
  date: string | null;
}

export type BoardStatus =
  | "pending_review"
  | "confirmed"
  | "scheduled"
  | "in_progress"
  | "done"
  | "skipped";

export interface BoardTasks {
  pending_review: TaskResponse[];
  confirmed: TaskResponse[];
  scheduled: TaskResponse[];
  in_progress: TaskResponse[];
  done: TaskResponse[];
  skipped: TaskResponse[];
}
