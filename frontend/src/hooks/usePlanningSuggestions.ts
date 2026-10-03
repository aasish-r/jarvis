import { useQuery } from "@tanstack/react-query";
import { listPlanning } from "../api/suggestions";
import { queryKeys } from "../lib/queryKeys";

export function usePlanningSuggestions(journalDate: string | null) {
  return useQuery({
    queryKey: queryKeys.suggestions.planning(journalDate),
    queryFn: () => listPlanning(journalDate!),
    enabled: Boolean(journalDate),
  });
}
