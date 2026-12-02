import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getHealthPage, placeHealthCard } from "../api/healthPage";
import { queryKeys } from "../lib/queryKeys";
import type { HealthCardPlacement } from "../types/healthPage";
import { useHealthApi } from "./useHealthApi";

/**
 * The Health page read model for the selected profile (#555). The Health page
 * and the Health prompts above the composer share this one query, so they can
 * never disagree. Effects (`fitness`, `sleep`, `goals`, `settings`, `health`)
 * keep it fresh after the Conversation writes.
 */
export function useHealthPage(enabled = true) {
  const { profileUserId } = useHealthApi();
  return useQuery({
    queryKey: queryKeys.health.page(profileUserId ?? "self"),
    queryFn: () => getHealthPage(profileUserId),
    enabled,
  });
}

/** Pin to top / Hide one card on the selected profile. */
export function usePlaceHealthCard() {
  const { profileUserId } = useHealthApi();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      key,
      placement,
    }: {
      key: string;
      placement: HealthCardPlacement;
    }) => placeHealthCard(key, placement, profileUserId),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.health.page() }),
  });
}
