import { useQuery } from "@tanstack/react-query";
import { getFocusCoach } from "../api/focusCoach";

export function focusCoachKey(weeks: number) {
  return ["mental", "focus-coach", weeks] as const;
}

export function useFocusCoach(weeks = 2) {
  return useQuery({
    queryKey: focusCoachKey(weeks),
    queryFn: () => getFocusCoach(weeks),
    staleTime: 30_000,
  });
}
