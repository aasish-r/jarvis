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
