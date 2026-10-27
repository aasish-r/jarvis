export interface Suggestion {
  id: string;
  type: string;
  body_text: string;
  parsed_data: Record<string, unknown>;
  goal_id: string | null;
  goal_name: string | null;
  input_source_id: string | null;
  created_at: string;
}

export type LifeArea = "work" | "personal";

export type PageId =
  | "today"
  | "journal"
  | "learnings"
  | "goals"
  | "notes"
  | "progress"
  | "tasks"
  | "settings"
  | "fitness"
  | "mental_health"
  | "whole_health"
  | "planner";

/**
 * The backend's root `{error, message}` envelope (also accepted nested under
 * `detail`). This is the wire shape; read failures through
 * `frontend/src/api/errors.ts::apiErrorOf` instead of casting to it.
 *
 * `error` is an open string: the backend owns the code vocabulary, and a route
 * may emit a newer code before this file learns it. Nothing in the client
 * branches on the value (call sites read `apiErrorOf(error).message`), so a
 * closed union here would only add a second, stale list of codes.
 */
export interface ApiError {
  error: string;
  message: string;
}

/** The failure classes `normalizeApiError` can tell apart without reading text. */
export type ApiErrorKind =
  | "http"
  | "network"
  | "timeout"
  | "canceled"
  | "unknown";

/**
 * The one normalized failure shape every call site reads (`apiErrorOf`).
 *
 * `message` is always usable: server-authored when an envelope carried one,
 * otherwise the most specific local fallback. `code` is the server's machine
 * code when the envelope carried one, and `details` is the rest of the
 * envelope payload (e.g. `{tasks}` for `similar_tasks`).
 */
export interface NormalizedApiError {
  kind: ApiErrorKind;
  /** HTTP status, present when a response arrived. */
  status?: number;
  /** Envelope code: the root `error`, or `detail.error` / `detail.code`. */
  code?: string;
  /** Server-authored when available, otherwise the most specific local text. */
  message: string;
  /** Payload fields beyond the envelope's own code/message keys. */
  details?: Record<string, unknown>;
  /** Whether `message` came from the server rather than a local fallback. */
  serverMessage: boolean;
}
