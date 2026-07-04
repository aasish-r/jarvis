import type {
  Learning,
  LearningCreate,
  LearningDetail,
  LearningEvidence,
  LearningEvidenceCreate,
  LearningPatch,
} from "../types/api";
import api from "./client";

export async function listLearnings(
  status: "active" | "archived" = "active",
): Promise<Learning[]> {
  const res = await api.get<Learning[]>("/learnings", { params: { status } });
  return res.data;
}

export async function getLearning(id: string): Promise<LearningDetail> {
  const res = await api.get<LearningDetail>(`/learnings/${id}`);
  return res.data;
}

export async function createLearning(
  payload: LearningCreate,
): Promise<Learning> {
  const res = await api.post<Learning>("/learnings", payload);
  return res.data;
}

export async function updateLearning(
  id: string,
  patch: LearningPatch,
): Promise<Learning> {
  const res = await api.patch<Learning>(`/learnings/${id}`, patch);
  return res.data;
}

export async function archiveLearning(id: string): Promise<void> {
  await api.delete(`/learnings/${id}`);
}

export async function createLearningEvidence(
  learningId: string,
  payload: LearningEvidenceCreate,
): Promise<LearningEvidence> {
  const res = await api.post<LearningEvidence>(
    `/learnings/${learningId}/evidence`,
    payload,
  );
  return res.data;
}
