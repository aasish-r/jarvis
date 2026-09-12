import type { WeeklySummary, WeeklySummaryPreview } from "../types/journal";
import api from "./client";

export async function getHistory(): Promise<WeeklySummaryPreview[]> {
  const res = await api.get<WeeklySummaryPreview[]>("/weekly-summary/history");
  return res.data;
}

export async function getByWeek(weekStart: string): Promise<WeeklySummary> {
  const res = await api.get<WeeklySummary>(`/weekly-summary?week=${weekStart}`);
  return res.data;
}
