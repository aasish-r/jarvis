// ---- Memory API types ----

/** The display grouping a remembered fact belongs to (assigned by the server). */
export type MemoryCategory =
  | "person"
  | "preference"
  | "schedule"
  | "home"
  | "money"
  | "other"
  | "private";

/** What a plain create or edit may set; `private` is written only through `PUT /api/memories/private`. */
export type EditableMemoryCategory = Exclude<MemoryCategory, "private">;

/**
 * The private-fact vocabulary (#543). Scope: `card_last4` -> card account id,
 * `customer_id` -> institution name, `statement_password` -> account id or
 * `cas:depository` / `cas:rta`; the rest are unscoped.
 */
export type PrivateField =
  | "first_name"
  | "last_name"
  | "date_of_birth"
  | "pan"
  | "mobile"
  | "card_last4"
  | "customer_id"
  | "statement_password";

/** What a read says about a private fact: which one, its label, that it is set. Never a value. */
export interface PrivateFactInfo {
  field: PrivateField;
  scope: string | null;
  scope_label: string;
  set: boolean;
}

/** `PUT /api/memories/private`: replace (or set) one private fact. */
export interface PrivateFactPut {
  field: PrivateField;
  scope?: string | null;
  value: string;
}

/**
 * `POST /api/memories/{id}/reveal` (#547): one private fact's value, for the
 * owner's own row only. Held in component memory while shown, never in the
 * query cache or browser storage.
 */
export interface PrivateFactReveal {
  value: string;
}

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
  /** Set only when `category` is `private` (#543); never carries the value. */
  private?: PrivateFactInfo | null;
}

export interface MemoryListResponse {
  memories: Memory[];
  total: number;
  enabled: boolean;
}

export interface MemoryCreate {
  text: string;
  category?: EditableMemoryCategory;
  schedule?: MemorySchedule | null;
}

export interface MemoryPatch {
  text?: string;
  category?: EditableMemoryCategory;
  schedule?: MemorySchedule | null;
}
