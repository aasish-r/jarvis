import api from "./client";
import type { FocusCoachResponse } from "../types/api";

export async function getFocusCoach(weeks = 2): Promise<FocusCoachResponse> {
  const response = await api.get<FocusCoachResponse>("/mental/focus-coach", {
    params: { weeks },
  });
  return response.data;
}
