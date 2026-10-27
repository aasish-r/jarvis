import type { AxiosAdapter } from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";
import api, {
  API_TIMEOUT_MS,
  awaitReconciled,
  type ReconcilableResponse,
} from "../../api/client";
import { queryClient } from "../../lib/queryClient";

/**
 * The client seam attaches the effects promise to every response and exposes
 * `awaitReconciled` so a caller can wait for settled cache state instead of
 * hand-invalidating after a write.
 */

function adapter(
  data: unknown,
  headers: Record<string, string> = {},
): AxiosAdapter {
  return async (config) => ({
    data,
    status: 200,
    statusText: "OK",
    headers,
    config,
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("request timeout", () => {
  it("applies the shared timeout so a stalled backend cannot hang callers", () => {
    // Without it `/auth/me` stays pending forever and the app can only show
    // "Loading…"; with it the request rejects and the UI offers a retry.
    expect(API_TIMEOUT_MS).toBeGreaterThan(0);
    expect(api.defaults.timeout).toBe(API_TIMEOUT_MS);
  });
});

describe("write reconciliation", () => {
  it("attaches the applied-effects promise to a response", async () => {
    const invalidate = vi
      .spyOn(queryClient, "invalidateQueries")
      .mockResolvedValue();
    const response = await api.get("/data", {
      adapter: adapter({ ok: true }, { "x-data-effects": "tasks" }),
    });

    const settlePromise = (response as ReconcilableResponse<unknown>)
      .effectsSettled;
    expect(settlePromise).toBeInstanceOf(Promise);
    await settlePromise;
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["backlog"] });
  });

  it("resolves read data immediately when the response declares no effects", async () => {
    const invalidate = vi
      .spyOn(queryClient, "invalidateQueries")
      .mockResolvedValue();
    const response = await api.get("/data", { adapter: adapter({ ok: true }) });

    await expect(awaitReconciled(response)).resolves.toEqual({ ok: true });
    expect(invalidate).not.toHaveBeenCalled();
  });

  it("does not resolve a write until its effects have settled", async () => {
    let settle!: () => void;
    const settled = new Promise<void>((resolve) => {
      settle = resolve;
    });
    vi.spyOn(queryClient, "invalidateQueries").mockReturnValue(settled);

    const response = await api.get("/data", {
      adapter: adapter(
        { ok: true },
        { "x-data-effects": "dayPlan:2026-10-22" },
      ),
    });
    let done = false;
    const pending = awaitReconciled(response).then((data) => {
      done = true;
      return data;
    });

    await Promise.resolve();
    expect(done).toBe(false);

    settle();
    await expect(pending).resolves.toEqual({ ok: true });
    expect(done).toBe(true);
  });

  it("applies typed client effects the server does not declare", async () => {
    const invalidate = vi
      .spyOn(queryClient, "invalidateQueries")
      .mockResolvedValue();
    const response = await api.get("/data", { adapter: adapter({ ok: true }) });

    await awaitReconciled(response, [
      { resource: "dayPlan", identity: "2026-10-22" },
    ]);

    expect(invalidate).toHaveBeenCalledWith({
      queryKey: ["dayPlan", "2026-10-22"],
    });
  });
});
