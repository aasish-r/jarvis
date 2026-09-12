import type { BoardTasks, ParsedTaskResponse, PlanWeekResponse, TaskCreate, TaskEvent, TaskInsight, TaskResponse, TaskUpdate } from "../types/tasks";
import api from "./client";

export async function listWeekTasks(date: string): Promise<TaskResponse[]> {
  const res = await api.get<TaskResponse[]>("/tasks/week", { params: { date } });
  return res.data;
}

export async function listBacklog(): Promise<TaskResponse[]> {
  const res = await api.get<TaskResponse[]>("/tasks/backlog");
  return res.data;
}

export async function listOpenTasks(): Promise<TaskResponse[]> {
  const res = await api.get<TaskResponse[]>("/tasks", { params: { status: "open" } });
  return res.data;
}

export async function createTask(data: TaskCreate): Promise<TaskResponse> {
  const res = await api.post<TaskResponse>("/tasks", data);
  return res.data;
}

export async function parseTask(text: string): Promise<ParsedTaskResponse> {
  const res = await api.post<ParsedTaskResponse>("/tasks/parse", { text });
  return res.data;
}

export async function scheduleTask(
  id: string,
  scheduledDate: string,
  scheduledTime?: string,
): Promise<TaskResponse> {
  const res = await api.patch<TaskResponse>(`/tasks/${id}/schedule`, {
    scheduled_date: scheduledDate,
    scheduled_time: scheduledTime,
  });
  return res.data;
}

export async function startTask(id: string): Promise<TaskResponse> {
  const res = await api.post<TaskResponse>(`/tasks/${id}/start`);
  return res.data;
}

export async function completeTask(id: string): Promise<TaskResponse> {
  const res = await api.post<TaskResponse>(`/tasks/${id}/complete`);
  return res.data;
}

export async function skipTask(id: string, reason?: string): Promise<TaskResponse> {
  const res = await api.post<TaskResponse>(`/tasks/${id}/skip`, { reason });
  return res.data;
}

export async function deferTask(
  id: string,
  newDate?: string,
  reason?: string,
): Promise<TaskResponse> {
  const res = await api.post<TaskResponse>(`/tasks/${id}/defer`, {
    new_date: newDate,
    reason,
  });
  return res.data;
}

export async function getTaskEvents(id: string): Promise<TaskEvent[]> {
  const res = await api.get<TaskEvent[]>(`/tasks/${id}/events`);
  return res.data;
}

export async function updateTask(id: string, patch: TaskUpdate): Promise<TaskResponse> {
  const res = await api.patch<TaskResponse>(`/tasks/${id}`, patch);
  return res.data;
}

export async function planWeek(date: string): Promise<PlanWeekResponse> {
  const res = await api.post<PlanWeekResponse>("/tasks/plan-week", null, {
    params: { date },
  });
  return res.data;
}

export async function getInsights(weekStart: string): Promise<TaskInsight[]> {
  const res = await api.get<TaskInsight[]>("/tasks/insights", {
    params: { week_start: weekStart },
  });
  return res.data;
}

export async function unscheduleTask(id: string): Promise<TaskResponse> {
  const res = await api.patch<TaskResponse>(`/tasks/${id}`, {
    scheduled_date: null,
    scheduled_time: null,
    status: "confirmed",
  });
  return res.data;
}

export async function updateGoalStatus(
  goalId: string,
  status: "active" | "inactive" | "completed",
): Promise<void> {
  await api.patch(`/goals/${goalId}/status`, { status });
}

export async function listBoardTasks(): Promise<BoardTasks> {
  const res = await api.get<BoardTasks>("/tasks/board");
  return res.data;
}

export async function deleteTask(id: string): Promise<void> {
  await api.delete(`/tasks/${id}`);
}

export async function reorderTask(
  id: string,
  args: { before_task_id?: string; after_task_id?: string },
): Promise<TaskResponse> {
  const res = await api.post<TaskResponse>(`/tasks/${id}/reorder`, args);
  return res.data;
}
