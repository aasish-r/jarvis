export interface UserSettings {
  id: string;
  push_level: number;
  enabled_widgets: string[];
  rail_collapsed_by_page: Record<string, boolean>;
  telegram_chat_id: string | null;
  telegram_linked: boolean;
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
  suggestion_count: number;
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
  why: string;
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
  why?: string;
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

export interface Task {
  id: string;
  user_id: string;
  title: string;
  description: string | null;
  priority: number;
  status: string;
  due_date: string | null;
  goal_id: string | null;
  source_id: string | null;
  ai_reasoning: string | null;
  estimated_minutes: number | null;
  effort_level: string | null;
  effort_category: string | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  completed_at: string | null;
  deferred_count: number;
  created_at: string;
  updated_at: string;
}

export interface TaskCreate {
  title: string;
  description?: string;
  priority?: number;
  due_date?: string;
  goal_id?: string;
  estimated_minutes?: number;
  effort_level?: string;
  effort_category?: string;
  scheduled_date?: string;
  scheduled_time?: string;
}

export interface TaskEvent {
  id: string;
  task_id: string;
  from_status: string;
  to_status: string;
  reason: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ParsedTask {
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

export type PageId =
  | "today"
  | "journal"
  | "goals"
  | "progress"
  | "weekly_summary"
  | "tasks"
  | "settings";

export type BoardStatus =
  | "pending_review"
  | "confirmed"
  | "scheduled"
  | "in_progress"
  | "done"
  | "skipped";

export interface BoardTasks {
  pending_review: Task[];
  confirmed: Task[];
  scheduled: Task[];
  in_progress: Task[];
  done: Task[];
  skipped: Task[];
}
