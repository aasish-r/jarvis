import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { InvokeActionResult } from "../types/conversation";
import { useViewActionInvoker } from "../hooks/useViewActionInvoker";
import {
  ViewActionsProvider,
  type ViewActions,
} from "../viewComponents/ViewActionsContext";
import type { ViewComponentAction } from "../viewComponents/registry";

const COMPLETE: ViewComponentAction = {
  capability: "tasks.complete",
  label: "Complete",
};

const ACTIONS: Record<string, ViewComponentAction> = {
  complete: COMPLETE,
  skip: { capability: "tasks.skip", label: "Skip" },
};

function makeActions(invokeAction: ViewActions["invokeAction"]): ViewActions {
  return {
    approvePending: vi.fn(async () => {}),
    rejectPending: vi.fn(async () => {}),
    undoAction: vi.fn(async () => {}),
    invokeAction,
  };
}

function wrapper(value: ViewActions) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <ViewActionsProvider value={value}>{children}</ViewActionsProvider>;
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

describe("useViewActionInvoker", () => {
  it("starts idle with no pending or results", () => {
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(vi.fn())) },
    );

    expect(result.current.busyKey).toBeNull();
    expect(result.current.pendingById).toEqual({});
    expect(result.current.resultFor("t1")).toBeUndefined();
  });

  it("routes an allowlisted action through the trust spine and tracks busy by action:id", async () => {
    const gate = deferred<InvokeActionResult>();
    const invokeAction = vi.fn(() => gate.promise);
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction)) },
    );

    let promise: Promise<InvokeActionResult | undefined> =
      Promise.resolve(undefined);
    act(() => {
      promise = result.current.invoke("complete", "t1", { task_id: "t1" });
    });

    expect(result.current.busyKey).toBe("complete:t1");
    expect(invokeAction).toHaveBeenCalledWith("tasks.list", "complete", {
      task_id: "t1",
    });

    await act(async () => {
      gate.resolve({ status: "executed" });
      await promise;
    });

    expect(result.current.busyKey).toBeNull();
    expect(result.current.resultFor("t1")).toEqual({ status: "executed" });
    expect(result.current.pendingById).toEqual({});
  });

  it("marks an item pending when the action returns pending", async () => {
    const invokeAction = vi.fn(async () => ({
      status: "pending",
      pending_action_id: "p1",
    }));
    const { result } = renderHook(
      () => useViewActionInvoker("goals.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction)) },
    );

    await act(async () => {
      await result.current.invoke("skip", "g1", { goal_id: "g1" });
    });

    expect(result.current.pendingById).toEqual({ g1: true });
    expect(result.current.resultFor("g1")).toEqual({
      status: "pending",
      pending_action_id: "p1",
    });
    expect(result.current.busyKey).toBeNull();
  });

  it("records results per item without leaking pending across ids", async () => {
    const invokeAction = vi
      .fn<ViewActions["invokeAction"]>()
      .mockResolvedValueOnce({ status: "pending" })
      .mockResolvedValueOnce({ status: "executed" });
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction)) },
    );

    await act(async () => {
      await result.current.invoke("complete", "t1", { task_id: "t1" });
      await result.current.invoke("complete", "t2", { task_id: "t2" });
    });

    expect(result.current.pendingById).toEqual({ t1: true });
    expect(result.current.resultFor("t1")).toEqual({ status: "pending" });
    expect(result.current.resultFor("t2")).toEqual({ status: "executed" });
  });

  it("clears busy even when the action rejects", async () => {
    const invokeAction = vi.fn(async () => {
      throw new Error("boom");
    });
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction)) },
    );

    await act(async () => {
      await expect(
        result.current.invoke("complete", "t1", { task_id: "t1" }),
      ).rejects.toThrow("boom");
    });

    expect(result.current.busyKey).toBeNull();
    expect(result.current.resultFor("t1")).toBeUndefined();
  });

  it("no-ops for an action outside the allowlist", async () => {
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction)) },
    );

    let outcome: InvokeActionResult | undefined;
    await act(async () => {
      outcome = await result.current.invoke("delete", "t1", { task_id: "t1" });
    });

    expect(outcome).toBeUndefined();
    expect(invokeAction).not.toHaveBeenCalled();
    expect(result.current.busyKey).toBeNull();
  });

  it("no-ops when the component has no id to invoke through", async () => {
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    const { result } = renderHook(
      () => useViewActionInvoker(undefined, ACTIONS),
      {
        wrapper: wrapper(makeActions(invokeAction)),
      },
    );

    let outcome: InvokeActionResult | undefined;
    await act(async () => {
      outcome = await result.current.invoke("complete", "t1", {
        task_id: "t1",
      });
    });

    expect(outcome).toBeUndefined();
    expect(invokeAction).not.toHaveBeenCalled();
  });
});
