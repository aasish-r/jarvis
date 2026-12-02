import api from "./client";
import type {
  GoalHistoryResponse,
  TransformationCalendarResponse,
} from "../types/progress";

export async function getTransformationCalendar(params: {
  goalId?: string | null;
  start: string;
  end: string;
}): Promise<TransformationCalendarResponse> {
  const res = await api.get<TransformationCalendarResponse>(
    "/progress/transformation-calendar",
    {
      params: {
        goal_id: params.goalId ?? undefined,
        start: params.start,
        end: params.end,
      },
    },
  );
  return res.data;
}

/**
 * A goal's history (#554): done items per day for `[start, end]` (inclusive
 * user-local dates; the server defaults to the current local month when both
 * are omitted) and every progress note of the goal and its descendants.
 */
export async function getGoalHistory(params: {
  goalId: string;
  start?: string;
  end?: string;
}): Promise<GoalHistoryResponse> {
  const res = await api.get<GoalHistoryResponse>("/progress/goal-history", {
    params: {
      goal_id: params.goalId,
      start: params.start,
      end: params.end,
    },
  });
  return res.data;
}
