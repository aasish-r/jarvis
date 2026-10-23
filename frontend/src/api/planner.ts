import type {
  AiPlanFeedback,
  AiPlanRequest,
  AiPlanResponse,
  CompletionOut,
  DayPlan,
  MomentumOut,
  RecurrenceScope,
  SlotCreateRequest,
  SlotUpdateRequest,
  TimeBlockOut,
} from "../types/planner";
import api, { awaitReconciled } from "./client";

export async function fetchDayPlan(date: string): Promise<DayPlan> {
  const res = await api.get<DayPlan>("/planner/day", { params: { date } });
  return res.data;
}

export async function createSlot(
  data: SlotCreateRequest,
): Promise<TimeBlockOut> {
  const res = await api.post<TimeBlockOut>("/planner/slots", data);
  return res.data;
}

export async function updateSlot(
  id: string,
  data: SlotUpdateRequest,
): Promise<TimeBlockOut> {
  const res = await api.patch<TimeBlockOut>(`/planner/slots/${id}`, data);
  return res.data;
}

export async function deleteSlot(
  id: string,
  scope?: RecurrenceScope,
): Promise<void> {
  await api.delete(`/planner/slots/${id}`, {
    params: scope ? { scope } : undefined,
  });
}

export async function completeSlot(id: string): Promise<CompletionOut> {
  const res = await api.post<CompletionOut>(`/planner/slots/${id}/complete`);
  return awaitReconciled(res);
}

export async function fetchMomentum(date: string): Promise<MomentumOut> {
  const res = await api.get<MomentumOut>("/planner/momentum", {
    params: { date },
  });
  return res.data;
}

export async function snoozeSlot(
  id: string,
): Promise<{ recommend_replan: boolean }> {
  const res = await api.post<{ recommend_replan: boolean }>(
    `/planner/slots/${id}/snooze`,
  );
  return res.data;
}

export async function cancelSlot(id: string): Promise<void> {
  await api.post(`/planner/slots/${id}/cancel`, {});
}

export async function startFocusSession(): Promise<TimeBlockOut> {
  const res = await api.post<TimeBlockOut>(
    "/planner/focus-sessions/start",
    undefined,
    {
      validateStatus: (status) => status === 200 || status === 409,
    },
  );
  return res.data;
}

export async function finishFocusSession(id: string): Promise<TimeBlockOut> {
  const res = await api.post<TimeBlockOut>(
    `/planner/focus-sessions/${id}/finish`,
  );
  return res.data;
}

// ---- AI Day Plan endpoints (Phase 11) ----

export async function generateAiPlan(
  date: string,
  planning_answer?: string,
  task_ids?: string[],
): Promise<AiPlanResponse> {
  const body: AiPlanRequest = { date, planning_answer, task_ids };
  const res = await api.post<AiPlanResponse>("/planner/ai-plan", body);
  return res.data;
}

export async function submitAiPlanFeedback(
  data: AiPlanFeedback,
): Promise<void> {
  await api.post("/planner/ai-plan/feedback", data);
}
