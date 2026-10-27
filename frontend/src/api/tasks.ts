import axios from "axios";
import type {
  BoardTasks,
  ParsedTaskFilter,
  ParsedTaskResponse,
  PlanWeekResponse,
  QuotaCard,
  SimilarTaskSummary,
  TaskCreate,
  TaskCreateResponse,
  TaskEvent,
  TaskFilter,
  TaskInsight,
  TaskListResult,
  TaskQuotaCreatedResponse,
  TaskResponse,
  TaskSeriesCreatedResponse,
  TaskSeriesResponse,
  TaskUpdate,
} from "../types/tasks";
import type { RecurrenceWireInput } from "../types/recurrence";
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
 * Create a task. A repeating rule may create only the internal series anchor:
 * a future-start date set returns the series identity and its first date, and a
 * quota returns the anchor's identity plus the current period and target — in
 * both cases no task row exists yet.
 */
export async function createTask(
  data: TaskCreate,
): Promise<TaskCreateResponse> {
  const res = await api.post<TaskCreateResponse>("/tasks", data);
  return res.data;
}

/** Whether a create response is the future-start date-set series payload. */
export function isSeriesCreatedResponse(
  response: TaskCreateResponse,
): response is TaskSeriesCreatedResponse {
  return "first_occurrence_date" in response;
}

/**
 * Whether a create response is the quota payload. A quota names no day, so
 * there is no task and no first occurrence — only the period's target.
 */
export function isQuotaCreatedResponse(
  response: TaskCreateResponse,
): response is TaskQuotaCreatedResponse {
  return "period_start" in response && "target_count" in response;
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

/**
 * The series-addressed repeat write (`PATCH /tasks/series/{series_id}`). A
 * quota has no occurrence row to address, so changing its target/cadence and
 * stopping it (`repeat: null`) go through this route instead of the task patch.
 */
export async function updateTaskSeries(
  seriesId: string,
  repeat: RecurrenceWireInput | null,
): Promise<TaskSeriesResponse> {
  const res = await api.patch<TaskSeriesResponse>(`/tasks/series/${seriesId}`, {
    repeat,
  });
  return res.data;
}

export async function planWeek(date: string): Promise<PlanWeekResponse> {
  const res = await api.post<PlanWeekResponse>("/tasks/plan-week", null, {
    params: { date },
  });
  return res.data;
}

/**
 * Log one quota completion on the local day it happened (default: the user's
 * today). The completion is an ordinary done task carrying the target snapshot;
 * a duplicate day is a 409. The write declares the `tasks` effect, so the board
 * and week reads refresh through the axios interceptor with no hand invalidation.
 */
export async function logQuota(
  seriesId: string,
  date?: string,
): Promise<TaskResponse> {
  const res = await api.post<TaskResponse>(
    `/tasks/series/${seriesId}/log`,
    date ? { date } : {},
  );
  return res.data;
}

/**
 * Every active quota card for the period containing `date` (default: today),
 * met ones included. The whiteboard embeds only the unmet cards; the Tasks week
 * summary uses this read so a met line still states "3 of 3 this week".
 */
export async function listQuotas(date?: string): Promise<QuotaCard[]> {
  const res = await api.get<QuotaCard[]>("/tasks/quotas", {
    params: date ? { date } : undefined,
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
