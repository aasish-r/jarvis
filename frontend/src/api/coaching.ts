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
  /** Optional: a drop can carry no reason, so the eight are never a gate. */
  reason?: CoachingReason;
  note?: string;
  /** Makes a retry safe: the server dedupes on it. */
  client_action_id?: string;
  /** Where the item went; required by the web for a move. */
  destination?: MoveDestinationInput;
  /**
   * Which occurrences a `dropped` block cancels. The web cancel popover sends
   * it in the same write; a non-recurring block sends `this`.
   */
  scope?: MoveDestinationScope;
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

/**
 * Board coach (#222). `observe` is a deterministic read over the user's own
 * board — no model call — called on open and after a qualifying gesture, never
 * on a timer. Its only write is the coaching signal-state row for an
 * observation it raises, so it declares the `coaching` effect.
 */
export type BoardCoachTrigger =
  | "opened"
  | "card_added"
  | "first_cross_off"
  | "stale_pulled"
  | "overcommitted";

/** The one grounded observation the board raises at a time. */
export interface BoardObservation {
  signal_id: string;
  statement: string;
  question: string;
  /** The real trigger behind the signal (days parked, moves, count). */
  sample_size: number;
  /** Where the fact comes from, e.g. the board or a task's history. */
  provenance: string;
  /** The card the note is about, so the margin never repeats it as a card. */
  subject_task_id?: string | null;
}

/** Why the coach is suggesting this; it also decides the Discuss wording. */
export type BoardSuggestionKind =
  | "carried"
  | "due_today"
  | "quick_win"
  | "due_this_week"
  | "stale";

/**
 * The margin heading a suggestion belongs to: where accepting it puts the card.
 * "Worth a look" is Discuss-only and moves nothing.
 */
export type BoardSuggestionSection = "today" | "this_week" | "worth_a_look";

/**
 * A proposal only. An actionable one is accepted with one `tasks.board_update`
 * gesture on the named card (`carried` keeps it today, `due_today`/`quick_win`
 * put it on today, `due_this_week` schedules it on `on_date`); the stale kind is
 * Discuss-only. Accept never creates a task.
 */
export interface BoardSuggestion {
  id: string;
  /** The instruction-style line the coach margin shows. */
  title: string;
  /** A plain human phrase, e.g. "carried 3 days" or "due Thu 27 Oct". */
  reason: string;
  kind: BoardSuggestionKind;
  /** The heading the margin shows it under; the server owns the grouping. */
  section: BoardSuggestionSection;
  /** The real task title, so Discuss names the task. */
  task_title: string;
  /** The existing task the suggestion acts on. */
  task_id: string;
  /** The day an `Add to this week` accept schedules; null for other kinds. */
  on_date?: string | null;
}

/** One learning card, and only when the journal-backed evidence exists. */
export interface BoardLearningCard {
  learning_id: string;
  title: string;
  lesson: string;
  evidence_count: number;
  source_date: string;
}

export interface BoardObserveResponse {
  observation: BoardObservation | null;
  /** The one ephemeral coach line; null when the push level suppresses it. */
  ambient_line: string | null;
  /** At most two per section; empty when the push level suppresses them. */
  suggestions: BoardSuggestion[];
  learning_card: BoardLearningCard | null;
  /** True when a second eligible observation exists behind the first. */
  more: boolean;
}

export interface BoardObserveInput {
  /** The user-local day the board is showing. Omitted = the user's today. */
  date?: string;
  trigger: BoardCoachTrigger;
}

export async function observeBoardCoach(
  input: BoardObserveInput,
  signal?: AbortSignal,
): Promise<BoardObserveResponse> {
  const res = await api.post<BoardObserveResponse>(
    "/coaching/board/observe",
    input,
    { signal },
  );
  return awaitReconciled(res);
}

export async function dismissBoardCoach(signalId: string): Promise<void> {
  const res = await api.post<{ ok: boolean }>("/coaching/board/dismiss", {
    signal_id: signalId,
  });
  await awaitReconciled(res);
}

/**
 * The model-ranked Coach order for the SOMEDAY drawer (round 2, point 6).
 *
 * A read-only coaching read: the server sends the parked cards' grounded facts
 * to the configured model once and validates the ranking, falling back to the
 * deterministic board order. `source` tells the drawer which one it received;
 * this call writes nothing.
 */
export interface BoardRankEntry {
  task_id: string;
  reason: string;
}

export interface BoardRankResponse {
  date: string;
  source: "model" | "fallback";
  ranking: BoardRankEntry[];
  generated_at: string;
}

export async function rankBoardCoach(
  input: { date?: string } = {},
): Promise<BoardRankResponse> {
  const res = await api.post<BoardRankResponse>("/coaching/board/rank", input);
  return awaitReconciled(res);
}
