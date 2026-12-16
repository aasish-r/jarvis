import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { InvokeActionResult } from "../types/conversation";
import {
  completionMessage,
  useViewActionInvoker,
} from "../hooks/useViewActionInvoker";
import { ToastContext, type ShowToast } from "../ui/useToast";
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

function wrapper(value: ViewActions, showToast: ShowToast = () => {}) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <ViewActionsProvider value={value}>
        <ToastContext.Provider value={showToast}>
          {children}
        </ToastContext.Provider>
      </ViewActionsProvider>
    );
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
    expect(result.current.busyItemId).toBeNull();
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
    expect(result.current.busyItemId).toBe("t1");
    expect(invokeAction).toHaveBeenCalledWith("tasks.list", "complete", {
      task_id: "t1",
    });

    await act(async () => {
      gate.resolve({ status: "executed" });
      await promise;
    });

    expect(result.current.busyKey).toBeNull();
    expect(result.current.busyItemId).toBeNull();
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

describe("useViewActionInvoker.run", () => {
  const FAILURE = "Couldn't mark that done. Try again.";

  it("applies optimistic state, shows the success line and calls onSuccess", async () => {
    const invokeAction = vi.fn(async () => ({
      status: "executed",
      output: { summary: "That's 1 of 2 today." },
    }));
    const showToast = vi.fn<ShowToast>();
    const apply = vi.fn();
    const rollback = vi.fn();
    const onSuccess = vi.fn();
    const actions = makeActions(invokeAction);
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(actions, showToast) },
    );

    let outcome: InvokeActionResult | undefined;
    await act(async () => {
      outcome = await result.current.run({
        actionId: "complete",
        itemId: "t1",
        params: { task_id: "t1" },
        optimistic: { apply, rollback },
        successMessage: (received) => completionMessage(received.output),
        failureMessage: FAILURE,
        onSuccess,
      });
    });

    expect(apply).toHaveBeenCalledTimes(1);
    expect(rollback).not.toHaveBeenCalled();
    expect(invokeAction).toHaveBeenCalledWith("tasks.list", "complete", {
      task_id: "t1",
    });
    expect(showToast).toHaveBeenCalledWith({
      message: "That's 1 of 2 today.",
    });
    expect(onSuccess).toHaveBeenCalledWith({
      status: "executed",
      output: { summary: "That's 1 of 2 today." },
    });
    expect(outcome).toEqual({
      status: "executed",
      output: { summary: "That's 1 of 2 today." },
    });
    expect(result.current.busyKey).toBeNull();
    expect(result.current.resultFor("t1")).toEqual(outcome);
  });

  it("rolls the optimistic state back and asks for confirmation on a staged write", async () => {
    const invokeAction = vi.fn(async () => ({
      status: "pending",
      pending_action_id: "p1",
    }));
    const showToast = vi.fn<ShowToast>();
    const rollback = vi.fn();
    const onSuccess = vi.fn();
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction), showToast) },
    );

    await act(async () => {
      await result.current.run({
        actionId: "complete",
        itemId: "t1",
        optimistic: { apply: vi.fn(), rollback },
        pendingMessage: "Confirm this in the conversation to finish.",
        successMessage: "Done — that counts.",
        failureMessage: FAILURE,
        onSuccess,
      });
    });

    expect(rollback).toHaveBeenCalledTimes(1);
    expect(showToast).toHaveBeenCalledWith({
      message: "Confirm this in the conversation to finish.",
    });
    expect(showToast).not.toHaveBeenCalledWith(
      expect.objectContaining({ message: "Done — that counts." }),
    );
    expect(onSuccess).not.toHaveBeenCalled();
    expect(result.current.pendingById).toEqual({ t1: true });
    expect(result.current.busyKey).toBeNull();
  });

  it("treats a staged write as resolved when the surface has no confirmation copy", async () => {
    const invokeAction = vi.fn(async () => ({ status: "pending" }));
    const showToast = vi.fn<ShowToast>();
    const rollback = vi.fn();
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction), showToast) },
    );

    await act(async () => {
      await result.current.run({
        actionId: "complete",
        itemId: "t1",
        optimistic: { apply: vi.fn(), rollback },
        successMessage: "Reopened — back to planned.",
        failureMessage: FAILURE,
      });
    });

    expect(rollback).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledWith({
      message: "Reopened — back to planned.",
    });
  });

  it("rolls the optimistic state back and shows the failure line when the write rejects", async () => {
    const invokeAction = vi.fn(async () => {
      throw new Error("nope");
    });
    const showToast = vi.fn<ShowToast>();
    const rollback = vi.fn();
    const onSuccess = vi.fn();
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction), showToast) },
    );

    let outcome: InvokeActionResult | undefined;
    await act(async () => {
      outcome = await result.current.run({
        actionId: "complete",
        itemId: "t1",
        optimistic: { apply: vi.fn(), rollback },
        failureMessage: FAILURE,
        onSuccess,
      });
    });

    expect(outcome).toBeUndefined();
    expect(rollback).toHaveBeenCalledTimes(1);
    expect(showToast).toHaveBeenCalledWith({
      message: FAILURE,
      tone: "danger",
    });
    expect(onSuccess).not.toHaveBeenCalled();
    expect(result.current.busyKey).toBeNull();
  });

  it("no-ops without the trust spine: no optimistic state, no write", async () => {
    const apply = vi.fn();
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    const { result } = renderHook(
      () => useViewActionInvoker(undefined, ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction)) },
    );

    let outcome: InvokeActionResult | undefined;
    await act(async () => {
      outcome = await result.current.run({
        actionId: "complete",
        itemId: "t1",
        optimistic: { apply, rollback: vi.fn() },
        failureMessage: FAILURE,
      });
    });

    expect(outcome).toBeUndefined();
    expect(apply).not.toHaveBeenCalled();
    expect(invokeAction).not.toHaveBeenCalled();
  });

  it("no-ops for an action outside the allowlist", async () => {
    const apply = vi.fn();
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction)) },
    );

    await act(async () => {
      await result.current.run({
        actionId: "delete",
        itemId: "t1",
        optimistic: { apply, rollback: vi.fn() },
        failureMessage: FAILURE,
      });
    });

    expect(apply).not.toHaveBeenCalled();
    expect(invokeAction).not.toHaveBeenCalled();
  });

  it("shows no success toast when the surface says nothing", async () => {
    const invokeAction = vi.fn(async () => ({ status: "executed" }));
    const showToast = vi.fn<ShowToast>();
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction), showToast) },
    );

    await act(async () => {
      await result.current.run({
        actionId: "complete",
        itemId: "t1",
        failureMessage: FAILURE,
      });
    });

    expect(showToast).not.toHaveBeenCalled();
  });

  it("offers Undo on an ambient write and undoes the action id", async () => {
    const invokeAction = vi.fn(async () => ({
      status: "executed",
      action_id: "action-1",
    }));
    const undoAction = vi.fn<(actionId: string) => Promise<void>>(
      async () => {},
    );
    const showToast = vi.fn<ShowToast>();
    const onUndone = vi.fn();
    const actions = makeActions(invokeAction);
    actions.undoAction = undoAction;
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.whiteboard", ACTIONS),
      { wrapper: wrapper(actions, showToast) },
    );

    await act(async () => {
      await result.current.run({
        actionId: "complete",
        itemId: "t1",
        successMessage: "Crossed off.",
        failureMessage: FAILURE,
        undo: {
          onUndone,
          failureMessage: "Couldn't undo that one. The board will refresh.",
        },
      });
    });

    expect(showToast).toHaveBeenCalledWith({
      message: "Crossed off.",
      actionLabel: "Undo",
      onAction: expect.any(Function),
    });

    await act(async () => {
      showToast.mock.calls[0][0].onAction?.();
    });

    expect(undoAction).toHaveBeenCalledWith("action-1");
    expect(onUndone).toHaveBeenCalledTimes(1);
  });

  it("shows the undo failure line when the spine cannot undo", async () => {
    const invokeAction = vi.fn(async () => ({
      status: "executed",
      action_id: "action-1",
    }));
    const undoAction = vi.fn(async () => {
      throw new Error("nope");
    });
    const showToast = vi.fn<ShowToast>();
    const actions = makeActions(invokeAction);
    actions.undoAction = undoAction;
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.whiteboard", ACTIONS),
      { wrapper: wrapper(actions, showToast) },
    );

    await act(async () => {
      await result.current.run({
        actionId: "complete",
        itemId: "t1",
        successMessage: "Crossed off.",
        failureMessage: FAILURE,
        undo: {
          failureMessage: "Couldn't undo that one. The board will refresh.",
        },
      });
    });

    await act(async () => {
      showToast.mock.calls[0][0].onAction?.();
    });

    expect(showToast).toHaveBeenLastCalledWith({
      message: "Couldn't undo that one. The board will refresh.",
      tone: "danger",
    });
  });

  it("holds the single-flight busy key while the write is in flight", async () => {
    const gate = deferred<InvokeActionResult>();
    const invokeAction = vi.fn(() => gate.promise);
    const { result } = renderHook(
      () => useViewActionInvoker("tasks.list", ACTIONS),
      { wrapper: wrapper(makeActions(invokeAction)) },
    );

    let promise: Promise<InvokeActionResult | undefined> =
      Promise.resolve(undefined);
    act(() => {
      promise = result.current.run({
        actionId: "complete",
        itemId: "t1",
        failureMessage: FAILURE,
      });
    });

    expect(result.current.busyKey).toBe("complete:t1");

    await act(async () => {
      gate.resolve({ status: "executed" });
      await promise;
    });

    expect(result.current.busyKey).toBeNull();
  });
});

describe("completionMessage", () => {
  it("falls back to the standing default", () => {
    expect(completionMessage(undefined)).toBe("Done — that counts.");
    expect(completionMessage({})).toBe("Done — that counts.");
  });

  it("uses the server summary and appends its milestone", () => {
    expect(completionMessage({ summary: "That's 1 of 2 today." })).toBe(
      "That's 1 of 2 today.",
    );
    expect(
      completionMessage({
        summary: "That's 2 of 2 today.",
        milestone: "Three days running.",
      }),
    ).toBe("That's 2 of 2 today. Three days running.");
  });
});
