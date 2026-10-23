import type { BoardOrderMode, WhiteboardRead } from "../types/whiteboard";
import api from "./client";

export interface WhiteboardReadParams {
  /** The user-local day to resolve, `YYYY-MM-DD`. Omitted = the user's today. */
  date?: string;
  /** The SOMEDAY drawer order. Omitted = the server-derived mode. */
  order?: BoardOrderMode;
}

/** The one board read: four zones, carried marks, counts and order in one call. */
export async function getWhiteboard(
  params: WhiteboardReadParams = {},
): Promise<WhiteboardRead> {
  const res = await api.get<WhiteboardRead>("/tasks/whiteboard", { params });
  return res.data;
}
