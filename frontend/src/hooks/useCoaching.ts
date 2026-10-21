import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  answerDigestItem,
  answerWeeklyReview,
  createDisposition,
  getCalibration,
  getDayLine,
  getDayReview,
  getDigest,
  getPlanVsActual,
  getWeeklyReview,
  startWeeklyReview,
  type DispositionInput,
} from "../api/coaching";
import { queryKeys } from "../lib/queryKeys";

/**
 * Coaching reads and writes.
 *
 * Every mutation invalidates the `coaching` family rather than hand-picking
 * keys: the day line, the day review and the digest are three views of the same
 * day, and letting one update while another stays cached is how a quiet line
 * starts disagreeing with the bell.
 */
const COACHING_KEYS = () => [
  queryKeys.coaching.dayLine(),
  queryKeys.coaching.dayReview(),
  queryKeys.coaching.planVsActual(),
  queryKeys.coaching.digest(),
  queryKeys.coaching.weeklyReview(),
  queryKeys.coaching.deviceToday(),
  queryKeys.coaching.calibration(),
];

export function useDayLine(date?: string) {
  return useQuery({
    queryKey: queryKeys.coaching.dayLine(date),
    queryFn: () => getDayLine(date),
    // The line is a read of one day's state; a stale day must not linger.
    staleTime: 60_000,
    retry: false,
  });
}

export function useDayReview(date?: string) {
  return useQuery({
    queryKey: queryKeys.coaching.dayReview(date),
    queryFn: () => getDayReview(date),
    staleTime: 60_000,
    retry: false,
  });
}

export function usePlanVsActual(date?: string) {
  return useQuery({
    queryKey: queryKeys.coaching.planVsActual(date),
    queryFn: () => getPlanVsActual(date),
    staleTime: 60_000,
    retry: false,
  });
}

export function useDigest(date?: string) {
  return useQuery({
    queryKey: queryKeys.coaching.digest(date),
    queryFn: () => getDigest(date),
    staleTime: 60_000,
    retry: false,
  });
}

function useInvalidateCoaching() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all(
      COACHING_KEYS().map((queryKey) =>
        queryClient.invalidateQueries({ queryKey }),
      ),
    );
}

export function useDisposition() {
  const invalidate = useInvalidateCoaching();
  return useMutation({
    mutationFn: (input: DispositionInput) => createDisposition(input),
    onSuccess: () => invalidate(),
  });
}

export function useDigestAnswer() {
  const invalidate = useInvalidateCoaching();
  return useMutation({
    mutationFn: ({
      itemId,
      outcome,
      reason,
      note,
    }: {
      itemId: string;
      outcome: "done" | "moved" | "dropped";
      reason?: Parameters<typeof answerDigestItem>[2];
      note?: string;
    }) => answerDigestItem(itemId, outcome, reason, note),
    onSuccess: () => invalidate(),
  });
}

export function useWeeklyReview(weekStart?: string) {
  return useQuery({
    queryKey: queryKeys.coaching.weeklyReview(weekStart),
    queryFn: () => getWeeklyReview(weekStart),
    staleTime: 60_000,
    retry: false,
  });
}

export function useWeeklyReviewAnswer() {
  const invalidate = useInvalidateCoaching();
  return useMutation({
    mutationFn: ({
      weekStart,
      step,
      answer,
    }: {
      weekStart: string;
      step: number;
      answer: Record<string, unknown>;
    }) => answerWeeklyReview(weekStart, step, answer),
    onSuccess: () => invalidate(),
  });
}

export function useStartWeeklyReview() {
  const invalidate = useInvalidateCoaching();
  return useMutation({
    mutationFn: (weekStart?: string) => startWeeklyReview(weekStart),
    onSuccess: () => invalidate(),
  });
}

export function useCalibration() {
  return useQuery({
    queryKey: queryKeys.coaching.calibration(),
    queryFn: () => getCalibration(),
    staleTime: 5 * 60_000,
    retry: false,
  });
}
