import axios from "axios";
import type { ApiError, NormalizedApiError } from "../types/api";

/**
 * The one adapter behind the axios seam.
 *
 * Every failed request crosses the response interceptor in `client.ts`, which
 * attaches the value this module computes so call sites never have to know the
 * wire shape. The backend speaks three failure envelopes:
 *
 * - `{"detail": "message"}` — a plain `HTTPException` (and the 500 handler's
 *   `{"detail": "Internal server error", "request_id": ...}`).
 * - `{"error": "code", "message": "..."}` — an `HTTPException` whose detail is
 *   a dict with an `error` key; the exception handler returns that dict at the
 *   root. The same dict nested under `detail` is accepted too.
 * - `{"detail": {"code": "...", "message": "...", ...payload}}` — a coded
 *   detail payload such as the task create's `similar_tasks` 409.
 *
 * `normalizeApiError` also classifies failures that never got a response
 * (network, timeout, cancellation) and non-axios `Error`s. It is pure, so a
 * plain object fixture in a test behaves exactly like a real rejection.
 */

/** Used when a failure carries no usable text at all. */
const UNKNOWN_ERROR_MESSAGE = "Unknown error";
/** Used only when an axios transport failure has no message of its own. */
const NETWORK_ERROR_MESSAGE = "Network error";
const TIMEOUT_ERROR_MESSAGE = "The request timed out";
const CANCELED_ERROR_MESSAGE = "The request was cancelled";

/** Axios codes that mean the request timed out rather than never connecting. */
const TIMEOUT_CODES = new Set(["ECONNABORTED", "ETIMEDOUT"]);

const ERROR_KINDS = new Set([
  "http",
  "network",
  "timeout",
  "canceled",
  "unknown",
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function nonEmptyString(value: unknown): string | undefined {
  return typeof value === "string" && value.trim() ? value : undefined;
}

/** The most specific message the thrown value itself carries. */
function errorMessage(error: unknown): string | undefined {
  if (error instanceof Error) return error.message || undefined;
  if (isRecord(error)) return nonEmptyString(error.message);
  return undefined;
}

/** Envelope fields that are not part of the error itself. */
function payloadOf(
  envelope: Record<string, unknown>,
  known: readonly string[],
): Record<string, unknown> | undefined {
  const payload = Object.fromEntries(
    Object.entries(envelope).filter(([key]) => !known.includes(key)),
  );
  return Object.keys(payload).length ? payload : undefined;
}

/** The root `{error, message}` envelope, if `data` is one. */
function rootEnvelope(data: Record<string, unknown>): ApiError | null {
  const code = nonEmptyString(data.error);
  if (!code || typeof data.message !== "string") return null;
  // The wire may carry a code newer than `ApiErrorCode`; normalize it anyway
  // rather than dropping the server's message because the union is behind.
  return { error: code as ApiError["error"], message: data.message };
}

/** A `detail` object (or the root body) whose code/message the adapter knows. */
function fromEnvelopeObject(
  base: NormalizedApiError,
  envelope: Record<string, unknown>,
): NormalizedApiError {
  const code = nonEmptyString(envelope.error) ?? nonEmptyString(envelope.code);
  const message = nonEmptyString(envelope.message);
  return {
    ...base,
    code,
    message: message ?? base.message,
    serverMessage: Boolean(message),
    details: payloadOf(envelope, ["error", "code", "message"]),
  };
}

/** Reads whichever envelope `data` is, falling back to the error's own text. */
function fromResponseData(
  data: unknown,
  status: number | undefined,
  error: unknown,
): NormalizedApiError {
  const base: NormalizedApiError = {
    kind: "http",
    status,
    message: errorMessage(error) ?? UNKNOWN_ERROR_MESSAGE,
    serverMessage: false,
  };
  if (!isRecord(data)) return base;

  const detail = data.detail;

  // 1. `{"detail": "message"}` — the common HTTPException shape.
  if (typeof detail === "string") {
    const message = nonEmptyString(detail);
    return {
      ...base,
      message: message ?? base.message,
      serverMessage: Boolean(message),
      details: payloadOf(data, ["detail"]),
    };
  }

  // 2. `{"detail": {"error" | "code", "message", ...payload}}` — coded detail.
  if (isRecord(detail)) return fromEnvelopeObject(base, detail);

  // 3. FastAPI request validation: `{"detail": [{loc, msg, type}, ...]}`.
  if (Array.isArray(detail)) {
    const first = detail.find(isRecord);
    const message = first ? nonEmptyString(first.msg) : undefined;
    return {
      ...base,
      message: message ?? base.message,
      serverMessage: Boolean(message),
      details: { validationErrors: detail },
    };
  }

  // 4. Root `{"error": "code", "message": "..."}` — a dict detail unwrapped by
  //    the backend's exception handler.
  const root = rootEnvelope(data);
  if (root) {
    return {
      ...base,
      code: root.error,
      message: nonEmptyString(root.message) ?? base.message,
      serverMessage: Boolean(nonEmptyString(root.message)),
      details: payloadOf(data, ["error", "message"]),
    };
  }

  return base;
}

/**
 * Collapse any thrown value into the one shape call sites read: the HTTP
 * envelope when a response arrived, else the transport failure class.
 */
export function normalizeApiError(error: unknown): NormalizedApiError {
  // A response means the request reached the server, even for the plain
  // response-shaped objects tests and older call sites throw.
  const response =
    isRecord(error) && isRecord(error.response) ? error.response : undefined;
  if (response) {
    const status =
      typeof response.status === "number" ? response.status : undefined;
    return fromResponseData(response.data, status, error);
  }

  if (axios.isAxiosError(error)) {
    const code = typeof error.code === "string" ? error.code : undefined;
    const message = errorMessage(error);
    if (code === "ERR_CANCELED" || error.name === "CanceledError") {
      return {
        kind: "canceled",
        message: message ?? CANCELED_ERROR_MESSAGE,
        serverMessage: false,
      };
    }
    if (code !== undefined && TIMEOUT_CODES.has(code)) {
      return {
        kind: "timeout",
        message: message ?? TIMEOUT_ERROR_MESSAGE,
        serverMessage: false,
      };
    }
    return {
      kind: "network",
      message: message ?? NETWORK_ERROR_MESSAGE,
      serverMessage: false,
    };
  }

  return {
    kind: "unknown",
    message: errorMessage(error) ?? UNKNOWN_ERROR_MESSAGE,
    serverMessage: false,
  };
}

/**
 * Attach the normalized failure to a rejection at the seam, so it is computed
 * once and every later reader sees the same value. The rejection object itself
 * and its shape are untouched.
 */
export function attachApiError(error: unknown): void {
  if (isRecord(error) && Object.isExtensible(error)) {
    error.apiError = normalizeApiError(error);
  }
}

function isNormalizedApiError(value: unknown): value is NormalizedApiError {
  return (
    isRecord(value) &&
    typeof value.kind === "string" &&
    ERROR_KINDS.has(value.kind) &&
    typeof value.message === "string" &&
    typeof value.serverMessage === "boolean"
  );
}

/**
 * The normalized failure for `error`: the value the axios seam attached, or a
 * fresh normalization for values that never crossed it (a GCS upload
 * rejection, a test fixture, a wrapped cause).
 */
export function apiErrorOf(error: unknown): NormalizedApiError {
  if (isRecord(error) && isNormalizedApiError(error.apiError)) {
    return error.apiError;
  }
  return normalizeApiError(error);
}
