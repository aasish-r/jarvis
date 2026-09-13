import { createContext, useContext } from "react";
import type { InvokeActionResult } from "../types/conversation";

/**
 * The actions a View Component may invoke back into the Conversation. Injected
 * by the transcript so components like the confirmation card stay presentational
 * and never talk to the API directly.
 */
export interface ViewActions {
  approvePending: (pendingId: string) => Promise<void>;
  rejectPending: (pendingId: string) => Promise<void>;
  undoAction: (actionId: string) => Promise<void>;
  invokeAction: (
    componentId: string,
    actionId: string,
    params: Record<string, unknown>,
  ) => Promise<InvokeActionResult>;
}

const ViewActionsContext = createContext<ViewActions | null>(null);

export const ViewActionsProvider = ViewActionsContext.Provider;

export function useViewActions(): ViewActions | null {
  return useContext(ViewActionsContext);
}
