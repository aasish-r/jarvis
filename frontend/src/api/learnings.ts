import type {
  Learning,
  LearningCreate,
  LearningDetail,
  LearningEvidence,
  LearningEvidenceCreate,
  LearningEvidenceWithLearning,
  LearningPatch,
} from "../types/learnings";
import api from "./client";

// Re-export for use by ProgressCalendar
export type { LearningEvidenceWithLearning };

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

/**
 * List learning evidence for a specific date.
 * Used by the progress calendar to show learning outcomes for a selected day.
 */
export async function listLearningEvidenceByDate(
  date: string,
): Promise<LearningEvidenceWithLearning[]> {
  const res = await api.get<LearningEvidenceWithLearning[]>(
    "/learnings/evidence",
    {
      params: { date },
    },
  );
  return res.data;
}

/**
 * List learning evidence for a date range.
 */
export async function listLearningEvidence(params: {
  start: string;
  end: string;
}): Promise<LearningEvidenceWithLearning[]> {
  const res = await api.get<LearningEvidenceWithLearning[]>(
    "/learnings/evidence",
    {
      params: { start: params.start, end: params.end },
    },
  );
  return res.data;
}
