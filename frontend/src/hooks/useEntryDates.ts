import { useQuery } from "@tanstack/react-query";
import { listEntryDates } from "../api/journal";
import { queryKeys } from "../lib/queryKeys";

export function useEntryDates(from: string, to: string) {
  const { data: entryDates = new Set<string>(), isLoading: loading } = useQuery(
    {
      queryKey: queryKeys.journal.entryDates(from, to),
      queryFn: async () => {
        const dates = await listEntryDates(from, to);
        return new Set(dates);
      },
    },
  );

  return { entryDates, loading };
}
