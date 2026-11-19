// ---- Memory API types ----

/** The display grouping a remembered fact belongs to (assigned by the server). */
export type MemoryCategory =
  | "person"
  | "preference"
  | "schedule"
  | "home"
  | "money"
  | "other";

/** Where the fact came from: told, or distilled from a purchase comment. */
export type MemorySource = "user_stated" | "journal_extracted" | "finance_note";

export type MemoryStatus = "active" | "forgotten";

/**
 * A weekly recurrence attached to a fact (for example the maid's Tue/Fri
 * visits). Mon=0, the task/planner convention. `next_occurrence` is derived
 * server-side and never stored.
 */
export interface MemorySchedule {
  weekdays: number[];
  time: string;
  duration_minutes?: number | null;
}

export interface Memory {
  id: string;
  text: string;
  category: MemoryCategory;
  schedule: MemorySchedule | null;
  source: MemorySource;
  status: MemoryStatus;
  created_at: string;
  updated_at: string;
  /** ISO datetime with the user-local offset, or null when the fact has no schedule. */
  next_occurrence: string | null;
}

export interface MemoryListResponse {
  memories: Memory[];
  total: number;
  enabled: boolean;
}

export interface MemoryCreate {
  text: string;
  category?: MemoryCategory;
  schedule?: MemorySchedule | null;
}

export interface MemoryPatch {
  text?: string;
  category?: MemoryCategory;
  schedule?: MemorySchedule | null;
}
