import { useMutation, useQuery } from "@tanstack/react-query";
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

export function useToggleMentalFocusHabit(date: string) {
  return useMutation({
    mutationFn: ({ id, done }: { id: string; done: boolean }) =>
      done
        ? completeFocusHabit(id, date)
        : deleteFocusHabitCompletion(id, date),
  });
}

export function useCreateMentalFocusHabit(date: string) {
  return useMutation({
    mutationKey: ["mental", "focus-habit", "create", date],
    mutationFn: (body: {
      title: string;
      match_keywords?: string[];
      active?: boolean;
    }) => createFocusHabit(body),
  });
}

export function usePatchMentalFocusHabit(date: string) {
  return useMutation({
    mutationKey: ["mental", "focus-habit", "patch", date],
    mutationFn: ({ id, body }: { id: string; body: FocusHabitWrite }) =>
      patchFocusHabit(id, body),
  });
}

export function useDeleteMentalFocusHabit(date: string) {
  return useMutation({
    mutationKey: ["mental", "focus-habit", "delete", date],
    mutationFn: (id: string) => deleteFocusHabit(id),
  });
}
