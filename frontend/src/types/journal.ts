export interface JournalSaveResponse {
  input_source_id: string;
  saved_at: string;
}

export interface JournalReceiptItem {
  entity_type: string;
  entity_id: string;
  label: string;
}

/** The active extraction receipt the journal read reports, if any. */
export interface AutoAddedReceipt {
  receipt_id: string;
  count: number;
  items: JournalReceiptItem[];
  suggestion_count: number;
}

export interface JournalEntry {
  input_source_id: string;
  text: string;
  date: string;
  extraction_status: string;
  saved_at: string;
  auto_added?: AutoAddedReceipt | null;
}

export interface ReceiptUndoItem {
  entity_type: string;
  entity_id: string;
  label: string;
  /** removed | kept | missing | unsupported */
  status: string;
  detail: string | null;
}

export interface ReceiptUndoResponse {
  receipt_id: string;
  /** undone | already_undone */
  status: string;
  removed: number;
  kept: number;
  failed: number;
  items: ReceiptUndoItem[];
}

export interface ExtractResponse {
  suggestion_count: number;
}

export interface DailyReflection {
  id: string;
  date: string;
  narrative: string;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
}

export interface WeeklyPattern {
  observation: string;
}

export interface WeeklyWellbeingCategory {
  category: string;
  active_seconds: number;
  opens: number;
}

export interface WeeklyWellbeingDistraction {
  domain: string;
  minutes: number;
}

export interface WeeklyWellbeing {
  active_minutes: number;
  by_category: WeeklyWellbeingCategory[];
  top_distractions: WeeklyWellbeingDistraction[];
}

export interface WeeklySummary {
  id: string;
  week_start: string;
  narrative: string;
  patterns: WeeklyPattern[];
  wins: string[] | null;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
  wellbeing_week: WeeklyWellbeing | null;
}

export interface WeeklySummaryPreview {
  week_start: string;
  week_end: string;
  narrative_preview: string;
  generated_at: string;
}

export interface MonthlyReflection {
  id: string;
  month_start: string;
  narrative: string;
  reflection_question: string;
  push_level_used: number;
  generated_at: string;
}

export interface MonthlyReflectionPreview {
  month_start: string;
  generated_at: string;
}

// --- Journal margin and prompts (#549, ADR-0059) ---------------------------
// Mirrors `backend/app/domains/journal/schemas.py`; that file documents the
// routes and who writes each field.

/**
 * A Journal note's state. `done` → `undone` (Undo); `needs_ok` → `done`
 * (a choice, or later writing, applied an undoable write), `resolved`
 * (applied, nothing to undo) or `declined` ("leave it" / rejected).
 */
export type JournalNoteState =
  | "done"
  | "needs_ok"
  | "undone"
  | "resolved"
  | "declined";

/**
 * One one-tap choice on an unclear `needs_ok` note. Choosing it runs
 * `capability` with `params` through the trust spine; `capability: null` is
 * "leave it" and declines the note.
 */
export interface JournalNoteChoice {
  id: string;
  label: string;
  capability: string | null;
  params: Record<string, unknown>;
}

/**
 * One margin note, placed level with `source_line`. Done + action id: Undo ·
 * Discuss. Needs_ok + choices: the choices. Needs_ok + pending action id:
 * Approve / Reject (the Conversation's pending-action routes).
 */
export interface JournalNote {
  id: string;
  date: string;
  source_line: string;
  state: JournalNoteState;
  label: string;
  ref_type: string | null;
  ref_id: string | null;
  assistant_action_id: string | null;
  pending_action_id: string | null;
  choices: JournalNoteChoice[];
  chosen_choice_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface JournalNotesResponse {
  date: string;
  notes: JournalNote[];
}

/** Who asked a Journal prompt: a coaching signal, or the journal reader. */
export type JournalPromptSource = "coach" | "journal";

/** One open Journal prompt: a question that names its subject. */
export interface JournalPrompt {
  id: string;
  source: JournalPromptSource;
  kind: string;
  question: string;
}

export interface JournalPromptsResponse {
  date: string;
  prompts: JournalPrompt[];
}

/** The prompt is accepted; `line` is the "Jarvis asked" line to append. */
export interface JournalPromptAcceptResponse {
  prompt_id: string;
  line: string;
}
