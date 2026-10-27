import { useCallback, useContext, useMemo, useState } from "react";
import type { InvokeActionResult } from "../types/conversation";
import { ToastContext } from "../ui/useToast";
import type { ViewComponentAction } from "../viewComponents/registry";
import { useViewActions } from "../viewComponents/ViewActionsContext";

/**
 * The optimistic UI one write shows while it is in flight. `apply` runs before
 * the trust-spine write; `rollback` restores the surface when the spine stages
 * the write for confirmation or rejects it. A successful write keeps whatever
 * `apply` set — the write's own declared Effect refetches the server truth.
 */
export interface OptimisticWrite {
  apply(): void;
  rollback(): void | Promise<void>;
}

/**
 * Everything one view write needs: which action to invoke, the copy its
 * lifecycle shows, and the side effects it runs. A caller declares the write;
 * the invoker owns the sequence (guard, optimistic apply, pending/success/
 * failure handling, optional Undo).
 */
export interface RunActionOptions {
  /** The allowlisted View Component action id, e.g. `complete`. */
  actionId: string;
  /** Keys the per-item busy/pending/result state: a block, task or goal id. */
  itemId: string;
  /** Params passed to the capability. */
  params?: Record<string, unknown>;
  /** Optimistic UI to apply before the write and roll back on pending/failure. */
  optimistic?: OptimisticWrite;
  /**
   * When set, a `pending` result means the spine staged the write for
   * confirmation: the optimistic state rolls back and this line is shown
   * instead of the success line. When omitted, a pending result resolves like
   * any other write — the surface has no confirmation step to explain.
   */
  pendingMessage?: string;
  /** Success toast; `null`/omitted shows no success toast. */
  successMessage?:
    | string
    | ((result: InvokeActionResult) => string | null | undefined);
  /** The line the surface shows when the write rejects. */
  failureMessage: string;
  /**
   * Offer Undo on the success toast. Only ambient writes do: they return an
   * `action_id` and append no assistant message, so the surface owns Undo.
   */
  undo?: {
    /** Runs after the spine confirms the undo. */
    onUndone?(): void;
    /** Toast when the undo rejects. */
    failureMessage: string;
  };
  /** Called after the success toast, for follow-on UI (a check-in, a refetch). */
  onSuccess?(result: InvokeActionResult): void;
}

/**
 * The action-invocation state a View Component host injects. Pane and Workspace
 * consume the same shape; the only difference is which affordances the host
 * adds (`ViewComponentAffordances`). Invoking an action is a write on the
 * Conversation's trust spine, so this hook owns the state every view action
 * machine duplicates: which action is in flight, which items await
 * confirmation, the last result per item, and (through `run`) the whole
 * lifecycle every caller used to re-derive.
 */
export interface ViewActionInvoker {
  /**
   * Invoke one allowlisted action against one item. `id` keys the per-item
   * state, so busy/pending/results stay scoped to the row the user acted on.
   * Resolves to the action result, or `undefined` when the component has no
   * trust spine to invoke through or the action is not on its allowlist.
   *
   * Only the verb: read-only/inline consumers that just need busy/result state
   * call this directly. Writes go through `run`.
   */
  invoke: (
    actionId: string,
    id: string,
    params?: Record<string, unknown>,
  ) => Promise<InvokeActionResult | undefined>;
  /**
   * The one view-write lifecycle: allowlist/trust-spine guard, single-flight
   * busy key, optimistic apply/rollback, pending confirmation, success copy,
   * failure rollback, optional Undo and `onSuccess`.
   *
   * Resolves to the action result, or `undefined` when the guard no-ops or the
   * write rejects (the surface has already been told).
   */
  run: (options: RunActionOptions) => Promise<InvokeActionResult | undefined>;
  /** The `actionId:id` currently in flight, or null when idle. */
  busyKey: string | null;
  /**
   * The item id currently in flight, or null when idle. Callers that only need
   * "is this row busy" (the whiteboard's per-card lock) read this instead of
   * slicing `busyKey` at its last colon.
   */
  busyItemId: string | null;
  /** Item ids whose last action returned `pending` (needs confirmation). */
  pendingById: Record<string, boolean>;
  /** The last result recorded for an item id. */
  resultFor: (id: string) => InvokeActionResult | undefined;
}

/**
 * The completion witness line shared by every completion toast: the server's
 * summary, its milestone suffix when present, and the standing default.
 */
export function completionMessage(
  output: { summary?: unknown; milestone?: unknown } | null | undefined,
): string {
  const summary =
    typeof output?.summary === "string"
      ? output.summary
      : "Done — that counts.";
  const milestone =
    typeof output?.milestone === "string" ? output.milestone : null;
  return milestone ? `${summary} ${milestone}` : summary;
}

/**
 * Owns the state and lifecycle for one View Component's actions. Components
 * read `useViewActions` transitively; the hook calls it so a component rendered
 * outside the Conversation (no spine) simply no-ops rather than throwing. The
 * toast is read the same optional way: a host without a `ToastProvider` (a
 * static Pane preview, a unit-rendered Planner) gets no notices rather than a
 * throw.
 */
export function useViewActionInvoker(
  componentId: string | undefined,
  actions: Record<string, ViewComponentAction> | undefined,
): ViewActionInvoker {
  const viewActions = useViewActions();
  const showToast = useContext(ToastContext);
  // One state holds both halves of the in-flight key: `busyKey` stays the
  // `actionId:id` string every surface compares against, and `busyItemId` is
  // the item half without the string surgery.
  const [busy, setBusy] = useState<{ key: string; itemId: string } | null>(
    null,
  );
  const busyKey = busy?.key ?? null;
  const busyItemId = busy?.itemId ?? null;
  const [pendingById, setPendingById] = useState<Record<string, boolean>>({});
  const [resultsById, setResultsById] = useState<
    Record<string, InvokeActionResult>
  >({});

  const invoke = useCallback(
    async (
      actionId: string,
      id: string,
      params: Record<string, unknown> = {},
    ) => {
      if (!viewActions || !componentId || !actions?.[actionId]) {
        return undefined;
      }
      setBusy({ key: `${actionId}:${id}`, itemId: id });
      try {
        const result = await viewActions.invokeAction(
          componentId,
          actionId,
          params,
        );
        setResultsById((prev) => ({ ...prev, [id]: result }));
        if (result.status === "pending") {
          setPendingById((prev) => ({ ...prev, [id]: true }));
        }
        return result;
      } finally {
        setBusy(null);
      }
    },
    [viewActions, componentId, actions],
  );

  const undoWrite = useCallback(
    async (actionId: string, undo: NonNullable<RunActionOptions["undo"]>) => {
      if (!viewActions) return;
      try {
        await viewActions.undoAction(actionId);
        undo.onUndone?.();
      } catch {
        showToast?.({ message: undo.failureMessage, tone: "danger" });
      }
    },
    [viewActions, showToast],
  );

  const run = useCallback(
    async (options: RunActionOptions) => {
      const { actionId, itemId, params, optimistic } = options;
      if (!viewActions || !componentId || !actions?.[actionId]) {
        return undefined;
      }

      optimistic?.apply();
      let result: InvokeActionResult | undefined;
      try {
        result = await invoke(actionId, itemId, params);
      } catch {
        await optimistic?.rollback();
        showToast?.({ message: options.failureMessage, tone: "danger" });
        return undefined;
      }
      if (!result) {
        // The guard changed between apply and invoke: never leave an optimistic
        // write the spine did not run.
        await optimistic?.rollback();
        return undefined;
      }

      if (result.status === "pending" && options.pendingMessage) {
        showToast?.({ message: options.pendingMessage });
        await optimistic?.rollback();
        return result;
      }

      const message =
        typeof options.successMessage === "function"
          ? options.successMessage(result)
          : options.successMessage;
      if (message) {
        if (options.undo && result.action_id) {
          const undoing = options.undo;
          const undoId = result.action_id;
          showToast?.({
            message,
            actionLabel: "Undo",
            onAction: () => void undoWrite(undoId, undoing),
          });
        } else {
          showToast?.({ message });
        }
      }
      options.onSuccess?.(result);
      return result;
    },
    [viewActions, componentId, actions, invoke, showToast, undoWrite],
  );

  const resultFor = useCallback((id: string) => resultsById[id], [resultsById]);

  return useMemo(
    () => ({ invoke, run, busyKey, busyItemId, pendingById, resultFor }),
    [invoke, run, busyKey, busyItemId, pendingById, resultFor],
  );
}
