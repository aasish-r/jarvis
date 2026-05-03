import type {
  ExtractResponse,
  JournalEntry,
  JournalSaveResponse,
} from "../types/api";
import api from "./client";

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

export async function listEntryDates(
  from: string,
  to: string,
): Promise<string[]> {
  const res = await api.get<{ dates: string[] }>(
    `/journal/dates?from_date=${from}&to_date=${to}`,
  );
  return res.data.dates;
}
