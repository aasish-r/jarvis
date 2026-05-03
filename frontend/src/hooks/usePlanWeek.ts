import { useMutation } from "@tanstack/react-query";
import { planWeek } from "../api/tasks";

export function usePlanWeek() {
  return useMutation({
    mutationFn: (weekStart: string) => planWeek(weekStart),
  });
}
