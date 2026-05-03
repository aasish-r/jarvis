import type {
  ArrangeWeekResponse,
  BoardTasks,
  ParsedTask,
  Task,
  TaskCreate,
  TaskEvent,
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
  scheduledTime?: string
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
  reason?: string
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

export async function updateTask(id: string, patch: Partial<Task>): Promise<Task> {
  const res = await api.patch<Task>(`/tasks/${id}`, patch);
  return res.data;
}

export async function arrangeWeek(date: string): Promise<ArrangeWeekResponse> {
  const res = await api.post<ArrangeWeekResponse>("/tasks/arrange-week", null, {
    params: { date },
  });
  return res.data;
}

export async function updateGoalStatus(
  goalId: string,
  status: "active" | "inactive" | "completed"
): Promise<void> {
  await api.patch(`/goals/${goalId}/status`, { status });
}

export async function listBoardTasks(): Promise<BoardTasks> {
  const res = await api.get<BoardTasks>("/tasks/board");
  return res.data;
}
