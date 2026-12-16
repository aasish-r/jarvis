import type {
  CompletionOut,
  DayPlan,
  RecurrenceScope,
  SlotCancelRequest,
  SlotCreateRequest,
  SlotUpdateRequest,
  SuggestedPlan,
  SuggestPlanRequest,
  TimeBlockOut,
} from "../types/planner";
import api, { awaitReconciled } from "./client";

export async function fetchDayPlan(date: string): Promise<DayPlan> {
  const res = await api.get<DayPlan>("/planner/day", { params: { date } });
  return res.data;
}

export async function createSlot(
  data: SlotCreateRequest,
): Promise<TimeBlockOut> {
  const res = await api.post<TimeBlockOut>("/planner/slots", data);
  return res.data;
}

export async function updateSlot(
  id: string,
  data: SlotUpdateRequest,
): Promise<TimeBlockOut> {
  const res = await api.patch<TimeBlockOut>(`/planner/slots/${id}`, data);
  return res.data;
}

export async function completeSlot(id: string): Promise<CompletionOut> {
  const res = await api.post<CompletionOut>(`/planner/slots/${id}/complete`);
  return awaitReconciled(res);
}

export async function snoozeSlot(
  id: string,
): Promise<{ recommend_replan: boolean }> {
  const res = await api.post<{ recommend_replan: boolean }>(
    `/planner/slots/${id}/snooze`,
  );
  return res.data;
}

/**
 * Cancel one block (the X gesture). `reason` is one of the eight or omitted;
 * `scope` says which occurrences a recurring slot's cancel covers. The write
 * stores the reason on the block itself — there is no disposition row.
 */
export async function cancelSlot(
  id: string,
  data: SlotCancelRequest = {},
): Promise<TimeBlockOut> {
  const res = await api.post<TimeBlockOut>(`/planner/slots/${id}/cancel`, data);
  return awaitReconciled(res);
}

/**
 * Delete one block outright, whatever its status. Unlike a cancel (which
 * records that the slot did not happen) nothing is kept. `scope` says which
 * occurrences of a recurring slot go; only `this` can be restored.
 */
export async function deleteSlot(
  id: string,
  scope: RecurrenceScope = "this",
): Promise<void> {
  const res = await api.delete<{ ok: true }>(`/planner/slots/${id}`, {
    params: { scope },
  });
  await awaitReconciled(res, DELETE_EFFECTS);
}

/** Undo a `scope=this` delete. */
export async function restoreSlot(id: string): Promise<TimeBlockOut> {
  const res = await api.post<TimeBlockOut>(`/planner/slots/${id}/restore`);
  return awaitReconciled(res, DELETE_EFFECTS);
}

// A delete or restore dirties the day, its momentum and the tasks the slot
// held. The server declares these; naming them here keeps the screen right even
// if a declaration is missing.
const DELETE_EFFECTS = [
  { resource: "dayPlan" },
  { resource: "momentum" },
  { resource: "tasks" },
] as const;

export async function startFocusSession(): Promise<TimeBlockOut> {
  const res = await api.post<TimeBlockOut>(
    "/planner/focus-sessions/start",
    undefined,
    {
      validateStatus: (status) => status === 200 || status === 409,
    },
  );
  return res.data;
}

// ---- Deterministic day suggestion (board handoff) ----

/**
 * Ask the server for a suggested plan. `taskIds` is the board's ordered TODAY
 * selection; omitted means the computed day's unscheduled tasks in their
 * computed order. A read: nothing is booked until the caller accepts a block.
 */
export async function suggestPlan(
  date: string,
  taskIds?: string[],
): Promise<SuggestedPlan> {
  const body: SuggestPlanRequest = { date, task_ids: taskIds };
  const res = await api.post<SuggestedPlan>("/planner/suggest", body);
  return res.data;
}
