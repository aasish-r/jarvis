import type { WeeklySummary } from "../types/api";
import api from "./client";

export async function getLatest(): Promise<WeeklySummary> {
  const res = await api.get<WeeklySummary>("/weekly-summary/latest");
  return res.data;
}

export async function getByWeek(weekStart: string): Promise<WeeklySummary> {
  const res = await api.get<WeeklySummary>(
    `/weekly-summary?week=${weekStart}`,
  );
  return res.data;
}
