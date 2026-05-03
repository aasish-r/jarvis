import type { WeeklySummary } from "../types/api";
import api from "./client";

export async function getLatest(): Promise<WeeklySummary> {
  const res = await api.get<WeeklySummary>("/weekly-summaries/latest");
  return res.data;
}

export async function getByWeek(weekStart: string): Promise<WeeklySummary> {
  const res = await api.get<WeeklySummary>(
    `/weekly-summaries?week=${weekStart}`,
  );
  return res.data;
}
