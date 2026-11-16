/** Money (#358): the page-level actions both the page and its drawers share. */
import { useCallback } from "react";
import { useToast } from "../ui";
import { useConnectGmail } from "./useFinance";

/** One Gmail connect, with the one failure message, for every entry point. */
export function useGmailConnectAction() {
  const toast = useToast();
  const connect = useConnectGmail();
  const { mutate } = connect;
  const start = useCallback(() => {
    mutate(undefined, {
      onError: () =>
        toast({ message: "Gmail didn't open. Try again.", tone: "danger" }),
    });
  }, [mutate, toast]);
  return { connect: start, connecting: connect.isPending };
}

export interface UndoToastOptions {
  message: string;
  /** The reversing write; a rejection is reported, never swallowed. */
  undo(): Promise<unknown>;
  actionLabel?: string;
}

/** A toast whose action reverses the write, and says so when the undo fails. */
export function useUndoToast() {
  const toast = useToast();
  return useCallback(
    ({ message, undo, actionLabel = "Undo" }: UndoToastOptions) => {
      toast({
        message,
        actionLabel,
        onAction: () => {
          undo().catch((err: unknown) => {
            console.error("Undo failed", err);
            toast({ message: "Undo didn't go through.", tone: "danger" });
          });
        },
      });
    },
    [toast],
  );
}
