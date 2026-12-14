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
  const profileKey = profileUserId ?? "self";
  return useQuery({
    queryKey: queryKeys.health.day(profileKey, day ?? "today"),
    queryFn: () => getHealthDay(day, profileUserId),
    // Keep the previous day on screen while the next loads, but never carry one
    // person's day over to another profile.
    placeholderData: (previous, previousQuery) =>
      previousQuery?.queryKey[2] === profileKey ? previous : undefined,
  });
}
