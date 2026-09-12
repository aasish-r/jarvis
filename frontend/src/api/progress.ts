import api from "./client";
import type { TransformationCalendarResponse } from "../types/progress";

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
