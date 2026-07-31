import type { WeeklySummary } from "../types/api";
import api from "./client";

export interface WeeklySummaryPreview {
  week_start: string;
  week_end: string;
  narrative_preview: string;
  generated_at: string;
}

export async function getHistory(): Promise<WeeklySummaryPreview[]> {
  const res = await api.get<WeeklySummaryPreview[]>("/weekly-summary/history");
  return res.data;
}

export async function getByWeek(weekStart: string): Promise<WeeklySummary> {
  const res = await api.get<WeeklySummary>(`/weekly-summary?week=${weekStart}`);
  return res.data;
}
