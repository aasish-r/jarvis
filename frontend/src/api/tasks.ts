import type {
  BoardTasks,
  ParsedTask,
  PlanWeekResponse,
  Task,
  TaskCreate,
  TaskEvent,
  TaskInsight,
  TaskUpdate,
} from "../types/api";
import api from "./client";

export async function listWeekTasks(date: string): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks/week", { params: { date } });
  return res.data;
}

export async function listBacklog(): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks/backlog");
  return res.data;
}

export async function listOpenTasks(): Promise<Task[]> {
  const res = await api.get<Task[]>("/tasks", { params: { status: "open" } });
  return res.data;
}

export async function createTask(data: TaskCreate): Promise<Task> {
  const res = await api.post<Task>("/tasks", data);
  return res.data;
}

export async function parseTask(text: string): Promise<ParsedTask> {
  const res = await api.post<ParsedTask>("/tasks/parse", { text });
  return res.data;
}

export async function scheduleTask(
  id: string,
  scheduledDate: string,
  scheduledTime?: string,
): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}/schedule`, {
    scheduled_date: scheduledDate,
    scheduled_time: scheduledTime,
  });
  return res.data;
}

export async function startTask(id: string): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/start`);
  return res.data;
}

export async function completeTask(id: string): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/complete`);
  return res.data;
}

export async function skipTask(id: string, reason?: string): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/skip`, { reason });
  return res.data;
}

export async function deferTask(
  id: string,
  newDate?: string,
  reason?: string,
): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/defer`, {
    new_date: newDate,
    reason,
  });
  return res.data;
}

export async function getTaskEvents(id: string): Promise<TaskEvent[]> {
  const res = await api.get<TaskEvent[]>(`/tasks/${id}/events`);
  return res.data;
}

export async function updateTask(
  id: string,
  patch: TaskUpdate,
): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}`, patch);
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

export async function unscheduleTask(id: string): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}`, {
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
): Promise<Task> {
  const res = await api.post<Task>(`/tasks/${id}/reorder`, args);
  return res.data;
}
