import { useQuery } from "@tanstack/react-query";
import { getHealthDay } from "../api/healthPage";
import { queryKeys } from "../lib/queryKeys";
import { useHealthApi } from "./useHealthApi";

/**
 * One day of the Health page plus its week strip (#581). `day` undefined means
 * the record's today. The key sits under the page key, so the same Effects that
 * refresh the cards refresh the Day card and its dots.
 */
export function useHealthDay(day: string | undefined) {
  const { profileUserId } = useHealthApi();
  return useQuery({
    queryKey: queryKeys.health.day(profileUserId ?? "self", day ?? "today"),
    queryFn: () => getHealthDay(day, profileUserId),
    placeholderData: (previous) => previous,
  });
}
