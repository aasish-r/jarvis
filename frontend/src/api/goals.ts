import type { Goal, GoalCreate, GoalUpdate } from "../types/api";
import api from "./client";

export async function listGoals(): Promise<Goal[]> {
  const res = await api.get<Goal[]>("/goals");
  return res.data;
}

export async function createGoal(data: GoalCreate): Promise<Goal> {
  const res = await api.post<Goal>("/goals", data);
  return res.data;
}

export async function getGoal(id: string): Promise<Goal> {
  const res = await api.get<Goal>(`/goals/${id}`);
  return res.data;
}

export async function updateGoal(id: string, data: GoalUpdate): Promise<Goal> {
  const res = await api.patch<Goal>(`/goals/${id}`, data);
  return res.data;
}

export async function deleteGoal(id: string): Promise<void> {
  await api.delete(`/goals/${id}`);
}

export async function logGoalProgress(
  goalId: string,
  data: { note: string; date: string; sentiment?: number },
): Promise<void> {
  await api.post(`/goals/${goalId}/progress`, data);
}
