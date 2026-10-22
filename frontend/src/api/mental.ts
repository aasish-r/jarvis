import api from "./client";
import type {
  MentalFocusDashboard,
  MentalFocusOverview,
} from "../types/mental";

export interface MentalLogResponse {
  id: string;
  date: string;
  session_type: string;
  duration_minutes: number | null;
  mood_score: number | null;
  energy_level: number | null;
  distraction_count: number | null;
  flow_state: boolean | null;
  emotional_notes: string | null;
  status: string;
}

export async function getMentalLogs(): Promise<MentalLogResponse[]> {
  const res = await api.get<MentalLogResponse[]>("/mental/logs");
  return res.data;
}

export async function getMentalFocusOverview(
  date: string,
  weeks = 2,
): Promise<MentalFocusOverview> {
  const res = await api.get<MentalFocusOverview>("/mental/focus-overview", {
    params: { date, weeks },
  });
  return res.data;
}

export interface FocusHabitWrite {
  title?: string;
  match_keywords?: string[];
  active?: boolean;
  sort_rank?: number;
}

export async function getMentalFocusDashboard(
  date: string,
): Promise<MentalFocusDashboard> {
  const res = await api.get<MentalFocusDashboard>("/mental/focus-dashboard", {
    params: { date },
  });
  return res.data;
}

export async function completeFocusHabit(
  id: string,
  date: string,
): Promise<void> {
  await api.put(`/mental/focus-habits/${id}/completion`, null, {
    params: { date },
  });
}

export async function deleteFocusHabitCompletion(
  id: string,
  date: string,
): Promise<void> {
  await api.delete(`/mental/focus-habits/${id}/completion`, {
    params: { date },
  });
}

export async function createFocusHabit(body: {
  title: string;
  match_keywords?: string[];
  active?: boolean;
  sort_rank?: number;
}): Promise<void> {
  await api.post("/mental/focus-habits", body);
}

export async function patchFocusHabit(
  id: string,
  body: FocusHabitWrite,
): Promise<void> {
  await api.patch(`/mental/focus-habits/${id}`, body);
}

export async function deleteFocusHabit(id: string): Promise<void> {
  await api.delete(`/mental/focus-habits/${id}`);
}
