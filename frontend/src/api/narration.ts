import type { NarrationResponse } from "../types/api";
import api from "./client";

export async function getTodayNarration(): Promise<NarrationResponse> {
  const res = await api.get<NarrationResponse>("/narration/today");
  return res.data;
}
