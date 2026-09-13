import api from "./client";

export interface SleepLogResponse {
  id: string;
  date: string;
  bed_time: string | null;
  wake_time: string | null;
  quality_score: number | null;
  nap_minutes: number | null;
  notes: string | null;
  status: string;
}

export async function getSleepLogs(): Promise<SleepLogResponse[]> {
  const res = await api.get<SleepLogResponse[]>("/sleep/logs");
  return res.data;
}
