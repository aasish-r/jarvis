import type {
  CoachingReason,
  DailyDigest,
  DayLine,
  DeviceToday,
  DispositionOutcome,
  DispositionRefType,
  DispositionResult,
  PlanVsActual,
  WeeklyReviewDraft,
} from "../types/coaching";
import api, { awaitReconciled } from "./client";

/** Treat "no row yet" as an empty read rather than an error. */
async function getOrNull<T>(path: string, params?: object): Promise<T | null> {
  try {
    const res = await api.get<T>(path, { params });
    return res.data;
  } catch (error) {
    const status = (error as { response?: { status?: number } }).response
      ?.status;
    if (status === 404) return null;
    throw error;
  }
}

export async function getDayLine(date?: string): Promise<DayLine | null> {
  return getOrNull<DayLine>("/coaching/day-line", date ? { date } : undefined);
}

export async function getDeviceToday(): Promise<DeviceToday | null> {
  return getOrNull<DeviceToday>("/coaching/device/today");
}

export async function getPlanVsActual(
  date?: string,
): Promise<PlanVsActual | null> {
  return getOrNull<PlanVsActual>(
    "/coaching/plan-vs-actual",
    date ? { date } : undefined,
  );
}

/** Where a move sends the item (#207). */
export type MoveDestinationScope = "this" | "following" | "all";

/**
 * The structured destination of a move. A block sends offset-free local
 * `starts_at`/`ends_at` and its recurrence scope; a task sends its
 * `scheduled_date`/`scheduled_time`, or `backlog: true`. Only the fields the
 * item's own type reads are sent.
 */
export interface MoveDestinationInput {
  starts_at?: string;
  ends_at?: string;
  scope?: MoveDestinationScope;
  scheduled_date?: string;
  scheduled_time?: string | null;
  backlog?: boolean;
}

export interface DispositionInput {
  ref_type: DispositionRefType;
  ref_id: string;
  outcome: DispositionOutcome;
  reason?: CoachingReason;
  note?: string;
  /** Makes a retry safe: the server dedupes on it. */
  client_action_id?: string;
  /** Where the item went; required by the web for a move. */
  destination?: MoveDestinationInput;
  /** The user-local day the outcome belongs to (#207). */
  day?: string;
}

export async function createDisposition(
  input: DispositionInput,
): Promise<DispositionResult> {
  const res = await api.post<DispositionResult>(
    "/coaching/dispositions",
    input,
  );
  return awaitReconciled(res);
}

export async function skipCheckBack(
  suggestionId: string,
): Promise<{ skipped: boolean; suppressed_until: string }> {
  const res = await api.post<{ skipped: boolean; suppressed_until: string }>(
    `/coaching/check-backs/${suggestionId}/skip`,
  );
  return res.data;
}

export async function getDigest(date?: string): Promise<DailyDigest | null> {
  return getOrNull<DailyDigest>(
    "/coaching/digest",
    date ? { date } : undefined,
  );
}

export async function answerDigestItem(
  itemId: string,
  outcome: DispositionOutcome,
  reason?: CoachingReason,
  note?: string,
): Promise<void> {
  await api.post(`/coaching/digest/${itemId}/answer`, {
    status: outcome,
    reason,
    note,
  });
}

export async function getWeeklyReview(
  weekStart?: string,
): Promise<WeeklyReviewDraft | null> {
  return getOrNull<WeeklyReviewDraft>(
    "/coaching/review/current",
    weekStart ? { week_start: weekStart } : undefined,
  );
}

export async function startWeeklyReview(
  weekStart?: string,
): Promise<WeeklyReviewDraft> {
  const res = await api.post<WeeklyReviewDraft>("/coaching/review/start", {
    week_start: weekStart,
  });
  return res.data;
}

export async function answerWeeklyReview(
  weekStart: string,
  step: number,
  answer: Record<string, unknown>,
): Promise<WeeklyReviewDraft> {
  const res = await api.post<WeeklyReviewDraft>("/coaching/review/answer", {
    week_start: weekStart,
    step,
    answer,
  });
  return res.data;
}
