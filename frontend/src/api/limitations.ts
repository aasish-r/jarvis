import type { Limitation } from "../types/limitations";
import api from "./client";

export async function listLimitations(status = "open"): Promise<Limitation[]> {
  const res = await api.get<Limitation[]>("/limitations", {
    params: { status },
  });
  return res.data;
}

export async function closeLimitation(id: string): Promise<Limitation> {
  const res = await api.post<Limitation>(`/limitations/${id}/close`);
  return res.data;
}
