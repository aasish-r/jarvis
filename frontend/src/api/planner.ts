import type {
  AiPlanFeedback,
  AiPlanResponse,
  DayPlan,
  PlannerTimeBlock,
  SlotCreateRequest,
  SlotUpdateRequest,
} from "../types/api";
import api from "./client";

export async function fetchDayPlan(date: string): Promise<DayPlan> {
  const res = await api.get<DayPlan>("/planner/day", { params: { date } });
  return res.data;
}

export async function createSlot(
  data: SlotCreateRequest,
): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>("/planner/slots", data);
  return res.data;
}

export async function updateSlot(
  id: string,
  data: SlotUpdateRequest,
): Promise<PlannerTimeBlock> {
  const res = await api.patch<PlannerTimeBlock>(`/planner/slots/${id}`, data);
  return res.data;
}

export async function deleteSlot(id: string): Promise<void> {
  await api.delete(`/planner/slots/${id}`);
}

export async function snoozeSlot(id: string): Promise<{ recommend_replan: boolean }> {
  const res = await api.post<{ recommend_replan: boolean }>(`/planner/slots/${id}/snooze`);
  return res.data;
}

export async function cancelSlot(id: string): Promise<void> {
  await api.post(`/planner/slots/${id}/cancel`, {});
}

export async function startFocusSession(): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>("/planner/focus-sessions/start", undefined, {
    validateStatus: (status) => status === 200 || status === 409,
  });
  return res.data;
}

export async function finishFocusSession(id: string): Promise<PlannerTimeBlock> {
  const res = await api.post<PlannerTimeBlock>(`/planner/focus-sessions/${id}/finish`);
  return res.data;
}

// ---- AI Day Plan endpoints (Phase 11) ----

export async function generateAiPlan(date: string, planning_answer?: string): Promise<AiPlanResponse> {
  const res = await api.post<AiPlanResponse>("/planner/ai-plan", { date, planning_answer });
  return res.data;
}

export async function submitAiPlanFeedback(
  data: AiPlanFeedback,
): Promise<void> {
  await api.post("/planner/ai-plan/feedback", data);
}
