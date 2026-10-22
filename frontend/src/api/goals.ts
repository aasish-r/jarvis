import type {
  GoalCreate,
  GoalProgressResponse,
  GoalResponse,
  GoalUpdate,
} from "../types/goals";
import api from "./client";

export async function listGoals(): Promise<GoalResponse[]> {
  const res = await api.get<GoalResponse[]>("/goals");
  return res.data;
}

export async function createGoal(data: GoalCreate): Promise<GoalResponse> {
  const res = await api.post<GoalResponse>("/goals", data);
  return res.data;
}

export async function getGoal(id: string): Promise<GoalResponse> {
  const res = await api.get<GoalResponse>(`/goals/${id}`);
  return res.data;
}

export async function updateGoal(
  id: string,
  data: GoalUpdate,
): Promise<GoalResponse> {
  const res = await api.patch<GoalResponse>(`/goals/${id}`, data);
  return res.data;
}

export async function deleteGoal(id: string): Promise<void> {
  await api.delete(`/goals/${id}`);
}

export async function listGoalProgress(
  goalId: string,
): Promise<GoalProgressResponse[]> {
  const res = await api.get<GoalProgressResponse[]>(
    `/goals/${goalId}/progress`,
  );
  return res.data;
}

export async function logGoalProgress(
  goalId: string,
  data: { note: string; date: string; sentiment?: number },
): Promise<void> {
  await api.post(`/goals/${goalId}/progress`, data);
}
