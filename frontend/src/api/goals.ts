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
  data: { note: string; date: string },
): Promise<void> {
  await api.post(`/goals/${goalId}/progress`, data);
}

/** Undo a goal delete (#576): the goal returns with its notes and linked tasks. */
export async function restoreGoal(goalId: string): Promise<void> {
  await api.post(`/goals/${goalId}/restore`);
}

/** Soft-delete one progress note; `restoreGoalProgress` brings it back. */
export async function deleteGoalProgress(
  goalId: string,
  progressId: string,
): Promise<void> {
  await api.delete(`/goals/${goalId}/progress/${progressId}`);
}

export async function restoreGoalProgress(
  goalId: string,
  progressId: string,
): Promise<void> {
  await api.post(`/goals/${goalId}/progress/${progressId}/restore`);
}
