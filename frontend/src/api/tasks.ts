import axios from "axios";
import type {
  BoardTasks,
  ParsedTaskFilter,
  ParsedTaskResponse,
  PlanWeekResponse,
  SimilarTaskSummary,
  TaskCreate,
  TaskCreateResponse,
  TaskEvent,
  TaskFilter,
  TaskInsight,
  TaskListResult,
  TaskResponse,
  TaskUpdate,
} from "../types/tasks";
import api from "./client";

/** The `X-Total-Count` view count, or null when the header is absent/unparseable. */
function readTotal(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value !== "string") return null;
  const parsed = Number.parseInt(value, 10);
  return Number.isNaN(parsed) ? null : parsed;
}

export async function listWeekTasks(
  date: string,
  filter: TaskFilter = {},
): Promise<TaskListResult<TaskResponse[]>> {
  const res = await api.get<TaskResponse[]>("/tasks/week", {
    params: { date, ...filter },
  });
  return { data: res.data, total: readTotal(res.headers["x-total-count"]) };
}

export async function listBacklog(
  filter: TaskFilter = {},
): Promise<TaskListResult<TaskResponse[]>> {
  const res = await api.get<TaskResponse[]>("/tasks/backlog", {
    params: filter,
  });
  return { data: res.data, total: readTotal(res.headers["x-total-count"]) };
}

export async function listOpenTasks(
  filter: TaskFilter = {},
): Promise<TaskListResult<TaskResponse[]>> {
  const res = await api.get<TaskResponse[]>("/tasks", {
    params: { status: "open", ...filter },
  });
  return { data: res.data, total: readTotal(res.headers["x-total-count"]) };
}

/**
 * Tasks completed between the inclusive local days `start` and `end`,
 * oldest first. Used by the progress calendar to mark days and render a
 * selected day's completed tasks.
 */
export async function listCompletedTasks(params: {
  start: string;
  end: string;
}): Promise<TaskResponse[]> {
  const res = await api.get<TaskResponse[]>("/tasks/completed", {
    params: { start: params.start, end: params.end },
  });
  return res.data;
}

/**
 * Tasks completed on a specific day (local date).
 * Convenience wrapper for single-day queries.
 */
export async function listCompletedTasksByDate(
  date: string,
): Promise<TaskResponse[]> {
  const res = await api.get<TaskResponse[]>("/tasks", {
    params: { completed_on: date },
  });
  return res.data;
}

/**
 * Create a task. A repeating rule may create only the internal series anchor
 * when its first occurrence is in the future, so the response is either the
 * ordinary task or the future-start series payload.
 */
export async function createTask(
  data: TaskCreate,
): Promise<TaskCreateResponse> {
  const res = await api.post<TaskCreateResponse>("/tasks", data);
  return res.data;
}

/**
 * The existing tasks a create was refused for, or null when the error is not
 * that conflict. The create route answers 409 with
 * `{detail: {code: "similar_tasks", tasks: [...]}}`, so the caller can show the
 * candidates and retry the same create with `confirm_similar: true`.
 */
export function similarTasksFromError(
  error: unknown,
): SimilarTaskSummary[] | null {
  if (!axios.isAxiosError(error) || error.response?.status !== 409) return null;
  const detail: unknown = error.response.data?.detail;
  if (typeof detail !== "object" || detail === null) return null;
  if (!("code" in detail) || detail.code !== "similar_tasks") return null;
  if (!("tasks" in detail) || !Array.isArray(detail.tasks)) return null;
  return detail.tasks as SimilarTaskSummary[];
}

export async function parseTask(text: string): Promise<ParsedTaskResponse> {
  const res = await api.post<ParsedTaskResponse>("/tasks/parse", { text });
  return res.data;
}

export async function parseTaskFilter(text: string): Promise<ParsedTaskFilter> {
  const res = await api.post<ParsedTaskFilter>("/tasks/filter/parse", { text });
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

export async function skipTask(
  id: string,
  reason?: string,
): Promise<TaskResponse> {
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

/**
 * One task by id. The detail editor needs the full record, while a board card
 * only carries the summary fields — this is the read that fills the gap.
 */
export async function getTask(id: string): Promise<TaskResponse> {
  const res = await api.get<TaskResponse>(`/tasks/${id}`);
  return res.data;
}

export async function getTaskEvents(id: string): Promise<TaskEvent[]> {
  const res = await api.get<TaskEvent[]>(`/tasks/${id}/events`);
  return res.data;
}

export async function updateTask(
  id: string,
  patch: TaskUpdate,
): Promise<TaskResponse> {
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

export async function listBoardTasks(
  filter: TaskFilter = {},
): Promise<TaskListResult<BoardTasks>> {
  const res = await api.get<BoardTasks>("/tasks/board", { params: filter });
  return { data: res.data, total: readTotal(res.headers["x-total-count"]) };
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
