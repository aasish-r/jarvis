import { useQuery } from "@tanstack/react-query";
import { listEntryDates } from "../api/journal";

export function useEntryDates(from: string, to: string) {
  const { data: entryDates = new Set<string>(), isLoading: loading } = useQuery(
    {
      queryKey: ["entryDates", from, to],
      queryFn: async () => {
        const dates = await listEntryDates(from, to);
        return new Set(dates);
      },
    },
  );

  return { entryDates, loading };
}
