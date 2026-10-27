import type { AxiosAdapter } from "axios";
import { describe, expect, it } from "vitest";
import type { NormalizedApiError } from "../types/api";
import api from "./client";
import { apiErrorOf, attachApiError, normalizeApiError } from "./errors";
import { similarTasksFromError } from "./tasks";

/**
 * The adapter is pure, so most fixtures are plain objects: axios itself only
 * checks `isAxiosError === true`, which keeps these tests free of axios mocks.
 */

/** An axios rejection shaped without the axios classes. */
function axiosError(overrides: Record<string, unknown> = {}): unknown {
  return { isAxiosError: true, message: "Request failed", ...overrides };
}

function responseError(
  status: number,
  data: unknown,
  message = "Request failed",
): unknown {
  return axiosError({ message, response: { status, data } });
}

function attached(error: unknown): NormalizedApiError | undefined {
  return (error as { apiError?: NormalizedApiError }).apiError;
}

describe("normalizeApiError envelopes", () => {
  it("reads the `{detail: string}` HTTPException envelope", () => {
    const apiError = normalizeApiError(
      responseError(404, { detail: "Task not found" }),
    );

    expect(apiError).toMatchObject({
      kind: "http",
      status: 404,
      message: "Task not found",
      serverMessage: true,
    });
    expect(apiError.code).toBeUndefined();
    expect(apiError.details).toBeUndefined();
  });

  it("keeps the rest of an envelope body as details", () => {
    // The 500 handler returns `{"detail": ..., "request_id": ...}`.
    const apiError = normalizeApiError(
      responseError(500, {
        detail: "Internal server error",
        request_id: "req-123",
      }),
    );

    expect(apiError.message).toBe("Internal server error");
    expect(apiError.serverMessage).toBe(true);
    expect(apiError.details).toEqual({ request_id: "req-123" });
  });

  it("reads the root `{error, message}` coded envelope", () => {
    const apiError = normalizeApiError(
      responseError(409, {
        error: "already_resolved",
        message: "Suggestion is already approved.",
      }),
    );

    expect(apiError).toMatchObject({
      kind: "http",
      status: 409,
      code: "already_resolved",
      message: "Suggestion is already approved.",
      serverMessage: true,
    });
  });

  it("accepts the same coded envelope nested under `detail`", () => {
    const apiError = normalizeApiError(
      responseError(422, {
        detail: { error: "validation_error", message: "text is required" },
      }),
    );

    expect(apiError).toMatchObject({
      code: "validation_error",
      message: "text is required",
      serverMessage: true,
    });
  });

  it("reads the `{detail: {code, ...payload}}` similar_tasks envelope", () => {
    const tasks = [{ id: "task-1", title: "Finalise maid" }];
    const apiError = normalizeApiError(
      responseError(409, {
        detail: {
          code: "similar_tasks",
          message: "This looks like a task you already have.",
          tasks,
        },
      }),
    );

    expect(apiError).toMatchObject({
      kind: "http",
      status: 409,
      code: "similar_tasks",
      message: "This looks like a task you already have.",
      details: { tasks },
      serverMessage: true,
    });
  });

  it("keeps a coded payload even when the envelope has no message", () => {
    const apiError = normalizeApiError(
      responseError(409, { detail: { code: "similar_tasks", tasks: [] } }),
    );

    expect(apiError.code).toBe("similar_tasks");
    expect(apiError.details).toEqual({ tasks: [] });
    // Falls back to the rejection's own text instead of inventing a message.
    expect(apiError.message).toBe("Request failed");
    expect(apiError.serverMessage).toBe(false);
  });

  it("reads FastAPI request validation details", () => {
    const apiError = normalizeApiError(
      responseError(422, {
        detail: [
          { loc: ["body", "title"], msg: "Field required", type: "missing" },
        ],
      }),
    );

    expect(apiError.message).toBe("Field required");
    expect(apiError.serverMessage).toBe(true);
    expect(apiError.details).toEqual({
      validationErrors: [
        { loc: ["body", "title"], msg: "Field required", type: "missing" },
      ],
    });
  });

  it("ignores an empty detail string and keeps the transport message", () => {
    const apiError = normalizeApiError(responseError(400, { detail: "" }));

    expect(apiError.message).toBe("Request failed");
    expect(apiError.serverMessage).toBe(false);
  });

  it("treats a non-JSON error body as having no envelope", () => {
    const apiError = normalizeApiError(
      responseError(502, "<html>Bad Gateway</html>"),
    );

    expect(apiError).toMatchObject({
      kind: "http",
      status: 502,
      message: "Request failed",
      serverMessage: false,
    });
  });

  it("reads response-shaped objects that are not axios errors", () => {
    // Preserves what the hand-casts did for fixtures and wrapped rejections.
    const apiError = normalizeApiError({
      response: { data: { detail: "That slot is already cancelled." } },
    });

    expect(apiError).toMatchObject({
      kind: "http",
      message: "That slot is already cancelled.",
      serverMessage: true,
    });
    expect(apiError.status).toBeUndefined();
  });
});

describe("normalizeApiError transport failures", () => {
  it("classifies a network failure", () => {
    const apiError = normalizeApiError(
      axiosError({ code: "ERR_NETWORK", message: "Network Error" }),
    );

    expect(apiError).toEqual({
      kind: "network",
      message: "Network Error",
      serverMessage: false,
    });
  });

  it("has a message when an axios network failure carries none", () => {
    expect(normalizeApiError({ isAxiosError: true }).message).toBe(
      "Network error",
    );
  });

  it("classifies an axios timeout", () => {
    const apiError = normalizeApiError(
      axiosError({
        code: "ECONNABORTED",
        message: "timeout of 20000ms exceeded",
      }),
    );

    expect(apiError).toMatchObject({
      kind: "timeout",
      message: "timeout of 20000ms exceeded",
    });
  });

  it("classifies the clarified ETIMEDOUT timeout", () => {
    expect(
      normalizeApiError({ isAxiosError: true, code: "ETIMEDOUT" }),
    ).toEqual({
      kind: "timeout",
      message: "The request timed out",
      serverMessage: false,
    });
  });

  it("classifies a cancelled request", () => {
    const apiError = normalizeApiError(
      axiosError({ code: "ERR_CANCELED", message: "canceled" }),
    );

    expect(apiError).toEqual({
      kind: "canceled",
      message: "canceled",
      serverMessage: false,
    });
  });

  it("falls back to the Error's own message for a plain Error", () => {
    expect(normalizeApiError(new Error("Upload failed: 500"))).toEqual({
      kind: "unknown",
      message: "Upload failed: 500",
      serverMessage: false,
    });
  });

  it("has a fallback for values that are not errors at all", () => {
    for (const value of [null, undefined, 42, {}, { foo: "bar" }]) {
      expect(normalizeApiError(value)).toEqual({
        kind: "unknown",
        message: "Unknown error",
        serverMessage: false,
      });
    }
  });
});

describe("apiErrorOf", () => {
  it("returns the value the axios seam attached", () => {
    const rejection = responseError(409, {
      detail: { code: "similar_tasks", tasks: [] },
    });
    attachApiError(rejection);
    const normalized = attached(rejection);

    expect(normalized).toMatchObject({ code: "similar_tasks" });
    expect(apiErrorOf(rejection)).toBe(normalized);
  });

  it("normalizes values that never crossed the seam", () => {
    expect(apiErrorOf(new Error("boom"))).toEqual({
      kind: "unknown",
      message: "boom",
      serverMessage: false,
    });
  });

  it("ignores a malformed attached value", () => {
    const rejection = { isAxiosError: true, apiError: { kind: "bogus" } };

    expect(apiErrorOf(rejection)).toEqual({
      kind: "network",
      message: "Network error",
      serverMessage: false,
    });
  });
});

describe("axios seam", () => {
  it("attaches the normalized failure without changing the rejection", async () => {
    const rejection = {
      isAxiosError: true,
      message: "Request failed with status code 409",
      response: {
        status: 409,
        data: {
          detail: {
            code: "similar_tasks",
            message: "This looks like a task you already have.",
            tasks: [{ id: "task-1" }],
          },
        },
      },
    };
    const adapter: AxiosAdapter = async () => {
      throw rejection;
    };

    const caught: unknown = await api
      .get("/tasks", { adapter })
      .catch((error: unknown) => error);

    expect(caught).toBe(rejection);
    expect(apiErrorOf(caught)).toMatchObject({
      kind: "http",
      status: 409,
      code: "similar_tasks",
      message: "This looks like a task you already have.",
      details: { tasks: [{ id: "task-1" }] },
      serverMessage: true,
    });
  });
});

describe("migrated call sites", () => {
  it("similarTasksFromError reads the similar_tasks envelope", () => {
    const tasks = [
      {
        id: "task-1",
        reference_number: 1116,
        title: "Finalise maid",
        status: "scheduled",
        scheduled_date: "2026-05-12",
        completed_at: null,
      },
    ];
    const rejection = responseError(409, {
      detail: { code: "similar_tasks", tasks },
    });

    expect(similarTasksFromError(rejection)).toEqual(tasks);
  });

  it("similarTasksFromError ignores other failures", () => {
    expect(
      similarTasksFromError(responseError(400, { detail: "Invalid task" })),
    ).toBeNull();
    expect(
      similarTasksFromError(responseError(404, { detail: "Not found" })),
    ).toBeNull();
    expect(similarTasksFromError(new Error("Network Error"))).toBeNull();
  });
});
