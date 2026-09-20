import { useCallback, useMemo, useState } from "react";
import type { InvokeActionResult } from "../types/conversation";
import type { ViewComponentAction } from "../viewComponents/registry";
import { useViewActions } from "../viewComponents/ViewActionsContext";

/**
 * The action-invocation state a View Component host injects. Pane and Workspace
 * consume the same shape; the only difference is which affordances the host
 * adds (`ViewComponentAffordances`). Invoking an action is a write on the
 * Conversation's trust spine, so this hook owns the three pieces of state every
 * view action machine duplicates: which action is in flight, which items await
 * confirmation, and the last result per item.
 */
export interface ViewActionInvoker {
  /**
   * Invoke one allowlisted action against one item. `id` keys the per-item
   * state, so busy/pending/results stay scoped to the row the user acted on.
   * Resolves to the action result, or `undefined` when the component has no
   * trust spine to invoke through or the action is not on its allowlist.
   */
  invoke: (
    actionId: string,
    id: string,
    params?: Record<string, unknown>,
  ) => Promise<InvokeActionResult | undefined>;
  /** The `actionId:id` currently in flight, or null when idle. */
  busyKey: string | null;
  /** Item ids whose last action returned `pending` (needs confirmation). */
  pendingById: Record<string, boolean>;
  /** The last result recorded for an item id. */
  resultFor: (id: string) => InvokeActionResult | undefined;
}

/**
 * Owns busy/pending/result state for one View Component's actions. Components
 * read `useViewActions` transitively; the hook calls it so a component rendered
 * outside the Conversation (no spine) simply no-ops rather than throwing.
 */
export function useViewActionInvoker(
  componentId: string | undefined,
  actions: Record<string, ViewComponentAction> | undefined,
): ViewActionInvoker {
  const viewActions = useViewActions();
  const [busyKey, setBusyKey] = useState<string | null>(null);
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
      setBusyKey(`${actionId}:${id}`);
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
        setBusyKey(null);
      }
    },
    [viewActions, componentId, actions],
  );

  const resultFor = useCallback(
    (id: string) => resultsById[id],
    [resultsById],
  );

  return useMemo(
    () => ({ invoke, busyKey, pendingById, resultFor }),
    [invoke, busyKey, pendingById, resultFor],
  );
}
