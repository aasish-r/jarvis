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
 * When a memory reaches the model (#552, ADR-0060): `everywhere` every turn (at
 * most `EVERYWHERE_LIMIT`), `planning` / `money` / `health` / `food` with that
 * area's tool results, `looked_up` only when searched. Shown as "Used when".
 */
export type MemoryDomain =
  | "everywhere"
  | "planning"
  | "money"
  | "health"
  | "food"
  | "looked_up";

/** The Everywhere cap; the server refuses a ninth. */
export const EVERYWHERE_LIMIT = 8;

/** The groups in display order, with their one-line "used when" headings. */
export const MEMORY_GROUP_SPECS: {
  key: MemoryDomain;
  label: string;
  usedWhen: string;
}[] = [
  {
    key: "everywhere",
    label: "Everywhere",
    usedWhen: "Used in every conversation",
  },
  {
    key: "planning",
    label: "Planning",
    usedWhen: "Used when Jarvis plans or schedules",
  },
  {
    key: "money",
    label: "Money",
    usedWhen: "Used when Jarvis looks at your money",
  },
  {
    key: "health",
    label: "Health",
    usedWhen: "Used when Jarvis looks at your health",
  },
  {
    key: "food",
    label: "Food",
    usedWhen: "Used when Jarvis looks at your food",
  },
  {
    key: "looked_up",
    label: "Looked up",
    usedWhen: "Only used when Jarvis looks it up",
  },
];

/** The display label. `private` mirrors `category === "private"`. */
export type MemoryKind = "fact" | "preference" | "rule" | "lesson" | "private";

/** What a plain create or edit may set as the kind. */
export type EditableMemoryKind = Exclude<MemoryKind, "private">;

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
 * visits). Mon=0, the task/planner convention. `time` is optional: weekdays
 * alone are valid (a Mon–Fri rule). `next_occurrence` is derived server-side
 * and never stored.
 */
export interface MemorySchedule {
  weekdays: number[];
  time?: string | null;
  duration_minutes?: number | null;
}

export interface Memory {
  id: string;
  text: string;
  category: MemoryCategory;
  domain: MemoryDomain;
  kind: MemoryKind;
  schedule: MemorySchedule | null;
  source: MemorySource;
  /** The owner's own words the memory came from, when known. */
  source_quote?: string | null;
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
  domain?: MemoryDomain;
  kind?: EditableMemoryKind;
  source_quote?: string | null;
}

/** A partial edit. Setting `domain` moves the memory; a full Everywhere answers 400. */
export interface MemoryPatch {
  text?: string;
  category?: EditableMemoryCategory;
  schedule?: MemorySchedule | null;
  domain?: MemoryDomain;
  kind?: EditableMemoryKind;
  source_quote?: string | null;
}
