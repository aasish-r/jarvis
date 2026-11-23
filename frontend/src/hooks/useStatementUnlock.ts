import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { restoreMemory } from "../api/memories";
import { saveUnlockFact, submitUnlockPassword } from "../api/statementUnlock";
import { applyEffects } from "../lib/effects";
import type {
  UnlockFactRequest,
  UnlockFactResponse,
  UnlockPasswordRequest,
  UnlockPasswordResponse,
} from "../types/finance";

/**
 * The two answers a `statement_unlock` bell item takes. After either, the bell
 * and the ledger are refreshed through the shared Effects path so a statement
 * that opened shows its figures and a cleared item leaves the bell.
 */
export function useStatementUnlock() {
  const queryClient = useQueryClient();

  const refresh = useCallback(
    () =>
      applyEffects(queryClient, [
        { resource: "suggestions" },
        { resource: "finance" },
      ]),
    [queryClient],
  );

  const saveFact = useCallback(
    async (body: UnlockFactRequest): Promise<UnlockFactResponse> => {
      const result = await saveUnlockFact(body);
      await refresh();
      return result;
    },
    [refresh],
  );

  const sendPassword = useCallback(
    async (body: UnlockPasswordRequest): Promise<UnlockPasswordResponse> => {
      const result = await submitUnlockPassword(body);
      await refresh();
      return result;
    },
    [refresh],
  );

  /** Undo a corrected fact: restores the previous value, forgets the newer one. */
  const undoCorrection = useCallback(
    async (memoryId: string) => {
      await restoreMemory(memoryId);
      await applyEffects(queryClient, [{ resource: "memory" }]);
    },
    [queryClient],
  );

  return { saveFact, sendPassword, undoCorrection };
}
