import { useQuery } from "@tanstack/react-query";
import { listPlanning } from "../api/suggestions";

export function usePlanningSuggestions(journalDate: string | null) {
  return useQuery({
    queryKey: ["planningSuggestions", journalDate],
    queryFn: () => listPlanning(journalDate!),
    enabled: Boolean(journalDate),
  });
}
