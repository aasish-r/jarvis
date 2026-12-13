import type {
  SessionFeedbackCreate,
  SessionFeedbackOut,
  SessionFeedbackUpdate,
  TimeBlockOut,
} from "../types/planner";
import api from "./client";

/** Marks a planned block done through the one completion path (#575). */
export async function markSessionDone(blockId: string): Promise<TimeBlockOut> {
  const res = await api.post<{ slot: TimeBlockOut }>(
    `/planner/slots/${blockId}/complete`,
  );
  return res.data.slot;
}

export async function createSessionFeedback(
  blockId: string,
  payload: SessionFeedbackCreate,
): Promise<SessionFeedbackOut> {
  const res = await api.post<SessionFeedbackOut>(
    `/planner/slots/${blockId}/feedback`,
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
    `/planner/slots/${blockId}/feedback`,
    payload,
  );
  return res.data;
}

export async function getSessionFeedback(
  blockId: string,
): Promise<SessionFeedbackOut> {
  const res = await api.get<SessionFeedbackOut>(
    `/planner/slots/${blockId}/feedback`,
  );
  return res.data;
}

export async function deleteSessionFeedback(blockId: string): Promise<void> {
  await api.delete(`/planner/slots/${blockId}/feedback`);
}
