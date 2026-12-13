import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { isAxiosError } from "axios";
import { acceptFocusNext, getFocusChange, getFocusNext } from "../api/coaching";
import { acceptFocusTarget, getFocusDay, getFocusWeek } from "../api/mental";
import { listDomains, upsertDomain } from "../api/wellbeing";
import { queryKeys } from "../lib/queryKeys";
import type { FocusPeriod, FocusTargetAccept } from "../types/mental";
import type { FocusNextAccept } from "../types/coaching";

export function useFocusDay(date: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: queryKeys.mental.focusDay(date),
    queryFn: () => getFocusDay(date),
    staleTime: 30_000,
    retry: false,
  });
}

export function useFocusWeek(
  start: string,
  period: FocusPeriod,
  enabled = true,
) {
  return useQuery({
    enabled,
    queryKey: queryKeys.mental.focusWeek(start, period),
    queryFn: () => getFocusWeek(start, period),
    staleTime: 30_000,
    retry: false,
  });
}

/** The coaching routes answer 501 until they exist: that is "nothing yet". */
async function orNothingYet<T>(read: () => Promise<T>): Promise<T | null> {
  try {
    return await read();
  } catch (error) {
    if (isAxiosError(error) && error.response?.status === 501) return null;
    throw error;
  }
}

export function useFocusChange() {
  return useQuery({
    queryKey: queryKeys.coaching.focusChange(),
    queryFn: () => orNothingYet(getFocusChange),
    staleTime: 30_000,
    retry: false,
  });
}

export function useFocusNext() {
  return useQuery({
    queryKey: queryKeys.coaching.focusNext(),
    queryFn: () => orNothingYet(getFocusNext),
    staleTime: 30_000,
    retry: false,
  });
}

export function useAcceptFocusNext() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: FocusNextAccept) => acceptFocusNext(body),
    // The accept rewrites a Weekly review row too, so that draft is stale as well.
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ["coaching", "focus"] }),
        queryClient.invalidateQueries({
          queryKey: queryKeys.coaching.weeklyReview(),
        }),
      ]),
  });
}

/** A 409 means the offer is gone: the caller refetches either way. */
export function useAcceptFocusTarget() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: FocusTargetAccept) => acceptFocusTarget(body),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.mental.all() }),
  });
}

/** "Mark as work": the tracked item becomes category `professional`. */
export function useMarkAsWork() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (trackedItemId: string) => {
      const items = await listDomains();
      const item = items.find((i) => i.id === trackedItemId);
      if (!item) throw new Error("That app or site is no longer tracked");
      return upsertDomain({
        kind: item.kind,
        domain: item.domain,
        app_package: item.app_package,
        category: "professional",
      });
    },
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.mental.all() }),
  });
}
