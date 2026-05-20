import { useQuery } from "@tanstack/react-query";
import { getMeals } from "../api/fitness";

export function useMealsByDate(date: string) {
  return useQuery({
    queryKey: ["fitness", "meals", date],
    queryFn: () => getMeals(date),
    staleTime: 30_000,
  });
}
