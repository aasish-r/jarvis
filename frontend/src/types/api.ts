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
 * Machine-readable codes the backend can put in a failure envelope today.
 *
 * Two envelopes carry a code: the root `{error, message}` object the exception
 * handler returns for an `HTTPException` whose detail is a dict with an `error`
 * key (e.g. `already_resolved`), and the `{detail: {code, ...payload}}` object
 * (e.g. `similar_tasks`). `NormalizedApiError.code` stays an open string
 * because a route may start emitting a new code before this union learns it;
 * keep this list current when the backend's vocabulary changes.
 */
export type ApiErrorCode =
  | "already_resolved"
  | "not_a_check_back"
  | "expired"
  | "opened_not_approved"
  | "integrity"
  | "validation_error"
  | "extraction_failed"
  | "similar_tasks";

/**
 * The backend's root `{error, message}` envelope (also accepted nested under
 * `detail`). This is the wire shape; read failures through
 * `frontend/src/api/errors.ts::apiErrorOf` instead of casting to it.
 */
export interface ApiError {
  error: ApiErrorCode;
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
