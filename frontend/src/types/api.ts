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

export type LifeArea = "work" | "personal";

export type PageId =
  | "today"
  | "journal"
  | "learnings"
  | "goals"
  | "ideas"
  | "progress"
  | "tasks"
  | "settings"
  | "fitness"
  | "mental_health"
  | "whole_health"
  | "planner";

export interface ApiError {
  error:
    | "profile_incomplete"
    | "weight_log_conflict"
    | "food_not_found"
    | "extraction_failed"
    | "api_unavailable"
    | "validation_error";
  message: string;
  details?: Record<string, unknown>;
}
