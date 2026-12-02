import type { GoalCreate, GoalResponse, GoalUpdate } from "../types/goals";
import api from "./client";
import { defineResource } from "./resource";

const goals = defineResource<GoalResponse, GoalCreate, GoalUpdate>("/goals");

export const listGoals = (): Promise<GoalResponse[]> => goals.list();
export const createGoal = goals.create;
export const getGoal = goals.get;
export const updateGoal = goals.update;
export const deleteGoal = goals.remove;

export async function logGoalProgress(
  goalId: string,
  data: { note: string; date: string; sentiment?: number },
): Promise<void> {
  await api.post(`/goals/${goalId}/progress`, data);
}
