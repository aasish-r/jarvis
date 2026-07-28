import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  completeFocusHabit,
  createFocusHabit,
  deleteFocusHabit,
  deleteFocusHabitCompletion,
  getMentalFocusDashboard,
  getMentalFocusOverview,
  patchFocusHabit,
  type FocusHabitWrite,
} from "../api/mental";

export function mentalFocusDashboardKey(date: string) {
  return ["mental", "focus-dashboard", date] as const;
}

export function mentalFocusOverviewKey(date: string, weeks = 2) {
  return ["mental", "focus-overview", date, weeks] as const;
}

export function useMentalFocusOverview(date: string, weeks = 2) {
  return useQuery({
    queryKey: mentalFocusOverviewKey(date, weeks),
    queryFn: () => getMentalFocusOverview(date, weeks),
    staleTime: 30_000,
  });
}

export function useMentalFocusDashboard(date: string) {
  return useQuery({
    queryKey: mentalFocusDashboardKey(date),
    queryFn: () => getMentalFocusDashboard(date),
    staleTime: 30_000,
  });
}

function useInvalidateMentalFocus(date: string) {
  const qc = useQueryClient();
  return () =>
    qc.invalidateQueries({ queryKey: ["mental", "focus-overview", date] });
}

export function useToggleMentalFocusHabit(date: string) {
  const invalidate = useInvalidateMentalFocus(date);
  return useMutation({
    mutationFn: ({ id, done }: { id: string; done: boolean }) =>
      done
        ? completeFocusHabit(id, date)
        : deleteFocusHabitCompletion(id, date),
    onSuccess: () => {
      void invalidate();
    },
  });
}

export function useCreateMentalFocusHabit(date: string) {
  const invalidate = useInvalidateMentalFocus(date);
  return useMutation({
    mutationFn: (body: {
      title: string;
      match_keywords?: string[];
      active?: boolean;
    }) => createFocusHabit(body),
    onSuccess: () => {
      void invalidate();
    },
  });
}

export function usePatchMentalFocusHabit(date: string) {
  const invalidate = useInvalidateMentalFocus(date);
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: FocusHabitWrite }) =>
      patchFocusHabit(id, body),
    onSuccess: () => {
      void invalidate();
    },
  });
}

export function useDeleteMentalFocusHabit(date: string) {
  const invalidate = useInvalidateMentalFocus(date);
  return useMutation({
    mutationFn: (id: string) => deleteFocusHabit(id),
    onSuccess: () => {
      void invalidate();
    },
  });
}
