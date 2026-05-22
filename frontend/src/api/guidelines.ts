import type {
  Guideline,
  GuidelineCreate,
  GuidelinePatch,
} from "../types/api";
import api from "./client";

export async function listGuidelines(): Promise<Guideline[]> {
  const res = await api.get<Guideline[]>("/guidelines");
  return res.data;
}

export async function createGuideline(
  data: GuidelineCreate,
): Promise<Guideline> {
  const res = await api.post<Guideline>("/guidelines", data);
  return res.data;
}

export async function updateGuideline(
  id: string,
  patch: GuidelinePatch,
): Promise<Guideline> {
  const res = await api.patch<Guideline>(`/guidelines/${id}`, patch);
  return res.data;
}

// backend translates DELETE → archive (D-09)
export async function archiveGuideline(id: string): Promise<void> {
  await api.delete(`/guidelines/${id}`);
}
