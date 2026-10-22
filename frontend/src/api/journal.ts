import axios from "axios";
import type {
  DailyReflection,
  ExtractResponse,
  JournalEntry,
  JournalSaveResponse,
  MonthlyReflection,
  MonthlyReflectionPreview,
  WeeklySummary,
} from "../types/journal";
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

async function getOrNull<T>(url: string): Promise<T | null> {
  try {
    const res = await api.get<T>(url);
    return res.data;
  } catch (error) {
    if (axios.isAxiosError(error) && error.response?.status === 404) {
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
