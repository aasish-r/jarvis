import { useCallback, useEffect, useState } from "react";
import {
  approveSuggestion,
  dismissSuggestion,
  editSuggestion,
  getCount,
  listPending,
} from "../api/suggestions";
import type { Suggestion } from "../types/api";

export function useSuggestions() {
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [count, setCount] = useState(0);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    const [items, c] = await Promise.all([listPending(), getCount()]);
    setSuggestions(items);
    setCount(c);
    setLoading(false);
  }, []);

  useEffect(() => {
    refresh().catch(() => setLoading(false));
  }, [refresh]);

  const approve = useCallback(
    async (id: string) => {
      await approveSuggestion(id);
      await refresh();
    },
    [refresh],
  );

  const dismiss = useCallback(
    async (id: string) => {
      await dismissSuggestion(id);
      await refresh();
    },
    [refresh],
  );

  const edit = useCallback(
    async (id: string, bodyText: string) => {
      await editSuggestion(id, bodyText);
      await refresh();
    },
    [refresh],
  );

  return { suggestions, count, loading, approve, dismiss, edit, refresh };
}
