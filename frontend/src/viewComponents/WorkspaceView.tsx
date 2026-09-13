import { useMemo, type ReactNode } from "react";
import {
  ViewActionsProvider,
  useViewActions,
  type ViewActions,
} from "./ViewActionsContext";

/**
 * Hosts a View Component inside a Workspace. The Conversation already provides
 * the trust-spine actions (write auto-applies + undo); this wrapper delegates to
 * them but refetches the Workspace's own payload after an applied write so the
 * expanded form stays in sync with the row the action just created.
 */
export function WorkspaceView({
  onAction,
  children,
}: {
  onAction?: () => void;
  children: ReactNode;
}) {
  const spine = useViewActions();
  const value = useMemo<ViewActions | null>(() => {
    if (!spine) return null;
    return {
      ...spine,
      invokeAction: async (componentId, actionId, params) => {
        const result = await spine.invokeAction(componentId, actionId, params);
        if (result.status === "executed") onAction?.();
        return result;
      },
    };
  }, [spine, onAction]);

  if (!value) return <>{children}</>;
  return <ViewActionsProvider value={value}>{children}</ViewActionsProvider>;
}
