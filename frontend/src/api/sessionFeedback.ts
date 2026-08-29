import type {
  PlannerTimeBlock,
  SessionFeedbackCreate,
  SessionFeedbackOut,
  SessionFeedbackUpdate,
} from "../types/api";
import api from "./client";

export async function markSessionDone(
  blockId: string,
): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>(
    `/planner/sessions/${blockId}/done`,
  );
  return res.data;
}

export async function markSessionMissed(
  blockId: string,
): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>(
    `/planner/sessions/${blockId}/missed`,
  );
  return res.data;
}

export async function createSessionFeedback(
  blockId: string,
  payload: SessionFeedbackCreate,
): Promise<SessionFeedbackOut> {
  const res = await api.post<SessionFeedbackOut>(
    `/planner/sessions/${blockId}/feedback`,
    payload,
  );
  return res.data;
}

export async function createFocusCheckin(
  blockId: string,
  payload: SessionFeedbackCreate,
): Promise<SessionFeedbackOut> {
  const res = await api.post<SessionFeedbackOut>(
    `/planner/slots/${blockId}/feedback`,
    payload,
  );
  return res.data;
}

export async function updateSessionFeedback(
  blockId: string,
  payload: SessionFeedbackUpdate,
): Promise<SessionFeedbackOut> {
  const res = await api.patch<SessionFeedbackOut>(
    `/planner/sessions/${blockId}/feedback`,
    payload,
  );
  return res.data;
}

export async function getSessionFeedback(
  blockId: string,
): Promise<SessionFeedbackOut> {
  const res = await api.get<SessionFeedbackOut>(
    `/planner/sessions/${blockId}/feedback`,
  );
  return res.data;
}

export async function deleteSessionFeedback(blockId: string): Promise<void> {
  await api.delete(`/planner/sessions/${blockId}/feedback`);
}
