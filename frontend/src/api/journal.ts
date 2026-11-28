import type {
  DailyReflection,
  ExtractResponse,
  JournalEntry,
  JournalNote,
  JournalNotesResponse,
  JournalPromptAcceptResponse,
  JournalPromptsResponse,
  JournalSaveResponse,
  MonthlyReflection,
  MonthlyReflectionPreview,
  ReceiptUndoResponse,
  WeeklySummary,
} from "../types/journal";
import api from "./client";
import { apiErrorOf } from "./errors";

export async function saveEntry(
  date: string,
  text: string,
): Promise<JournalSaveResponse> {
  const res = await api.put<JournalSaveResponse>(`/journal/${date}`, { text });
  return res.data;
}

export async function getEntry(date: string): Promise<JournalEntry> {
  const res = await api.get<JournalEntry>(`/journal/${date}`);
  return res.data;
}

export async function listRecent(days: number = 7): Promise<JournalEntry[]> {
  const res = await api.get<JournalEntry[]>(`/journal/recent?days=${days}`);
  return res.data;
}

export async function extractEntry(date: string): Promise<ExtractResponse> {
  const res = await api.post<ExtractResponse>(`/journal/${date}/extract`);
  return res.data;
}

/**
 * Undo one extraction receipt's auto-created records. The route is idempotent:
 * a second call answers `already_undone` instead of undoing twice.
 */
export async function undoReceipt(
  receiptId: string,
): Promise<ReceiptUndoResponse> {
  const res = await api.post<ReceiptUndoResponse>(
    `/journal/receipts/${receiptId}/undo`,
  );
  return res.data;
}

/** The day's Journal margin notes, oldest first. */
export async function listJournalNotes(
  date: string,
): Promise<JournalNotesResponse> {
  const res = await api.get<JournalNotesResponse>(`/journal/${date}/notes`);
  return res.data;
}

/**
 * Tap one of a `needs_ok` note's choices. Undo and Approve/Reject are not here:
 * they reuse `undoAction`, `approvePendingAction` and `rejectPendingAction`
 * from `api/conversation`.
 */
export async function chooseJournalNote(
  noteId: string,
  choiceId: string,
): Promise<JournalNote> {
  const res = await api.post<JournalNote>(`/journal/notes/${noteId}/choose`, {
    choice_id: choiceId,
  });
  return res.data;
}

/** The day's open Journal prompts (coach first, then journal-source). */
export async function listJournalPrompts(
  date: string,
): Promise<JournalPromptsResponse> {
  const res = await api.get<JournalPromptsResponse>(
    `/coaching/digest/prompts?date=${date}`,
  );
  return res.data;
}

/** Accept a prompt; append the returned `line` with `appendAskedLine`. */
export async function acceptJournalPrompt(
  promptId: string,
): Promise<JournalPromptAcceptResponse> {
  const res = await api.post<JournalPromptAcceptResponse>(
    `/coaching/digest/${promptId}/accept`,
  );
  return res.data;
}

export async function listEntryDates(
  from: string,
  to: string,
): Promise<string[]> {
  const res = await api.get<{ dates: string[] }>(
    `/journal/dates?from_date=${from}&to_date=${to}`,
  );
  return res.data.dates;
}

async function getOrNull<T>(url: string): Promise<T | null> {
  try {
    const res = await api.get<T>(url);
    return res.data;
  } catch (error) {
    if (apiErrorOf(error).status === 404) {
      return null;
    }
    throw error;
  }
}

export function getDailyReflection(
  date: string,
): Promise<DailyReflection | null> {
  return getOrNull(`/daily-reflections?date=${date}`);
}

export function getWeeklySummary(
  weekStart: string,
): Promise<WeeklySummary | null> {
  return getOrNull(`/weekly-summary?week=${weekStart}`);
}

export function getMonthlyReflection(
  monthStart: string,
): Promise<MonthlyReflection | null> {
  return getOrNull(`/monthly-reflections?month=${monthStart}`);
}

export async function getMonthlyReflectionHistory(): Promise<
  MonthlyReflectionPreview[]
> {
  const res = await api.get<MonthlyReflectionPreview[]>(
    "/monthly-reflections/history",
  );
  return res.data.map(({ month_start, generated_at }) => ({
    month_start,
    generated_at,
  }));
}
