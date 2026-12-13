/**
 * The whiteboard read (#218/#219): one named read over the Tasks domain.
 *
 * A board card is a Task rendered as a sticky, not a separate entity. Zone comes
 * from the existing scheduling fields, order from `board_rank`, tint from
 * `note_color`, and `added_by` is the provenance marker. The read is
 * owner-scoped and never writes.
 */
import type { QuotaCard } from "./tasks";

export type BoardZone = "today" | "this_week" | "someday" | "crossed_off";

/** The four warm tint swatches; null on a card means "automatic by zone". */
export type NoteColor = "cream" | "butter" | "clay" | "sage";

/** The SOMEDAY drawer's ordering: the deterministic coach order or the user's. */
export type BoardOrderMode = "coach" | "mine";

/**
 * The zones a note can be placed into. CROSSED OFF is a drop target too, but a
 * drop there is a completion rather than a placement, so it is not a
 * `BoardPlaceZone`; restoring a crossed-off note stays with its button/menu.
 */
export type BoardPlaceZone = Exclude<BoardZone, "crossed_off">;

/** Every card of the board, keyed by zone. */
export type BoardZones = Record<BoardZone, BoardCard[]>;

/**
 * The two neighbours a board drop may name. `beforeTaskId` is the card the
 * moved one lands above; `afterTaskId` is the card it lands below.
 */
export interface BoardNeighbours {
  beforeTaskId?: string;
  afterTaskId?: string;
}

export interface BoardCard {
  task_id: string;
  /** The user-facing task reference, e.g. `T-1043`. */
  reference: string;
  title: string;
  zone: BoardZone;
  /**
   * The task's own status. "in_progress" reads "Started"; "skipped" stays on
   * Home's Today for the day it was skipped. Absent on a pre-#573 payload.
   */
  status?: string;
  /** With `board_rank`, the order key that keeps a crossed-off row in place. */
  created_at?: string;
  life_area: "work" | "personal";
  estimated_minutes: number | null;
  scheduled_date: string | null;
  scheduled_time: string | null;
  due_date: string | null;
  completed_at: string | null;
  deferred_count: number;
  /** Days a TODAY card has been carried from an earlier scheduled day. */
  carried_days: number;
  board_rank: number | null;
  note_color: NoteColor | null;
  added_by: "user" | "assistant" | null;
  /**
   * The quiet repeat badge label ("Daily", "Mon, Wed, Fri") for a recurring
   * occurrence; null for a one-off card. The rule itself is never exposed.
   */
  repeat_label?: string | null;
  /**
   * The read-only series identity of the row this card was materialized from;
   * null for a one-off card. The day token derives from it, so a row whose
   * repeat was removed still names its day.
   */
  series_id?: string | null;
}

/**
 * The quiet Missed/owed evidence for one recurring series. Derived from the
 * occurrence rows (a system close keeps its provenance; a past open day is
 * owed), so a closed day does not vanish without a trace. Additive.
 */
export interface BoardEvidence {
  series_id: string;
  title: string;
  /** Recent days the system closed quietly after the grace window. */
  missed: number;
  /** Past days still unmarked inside the grace window. */
  owed: number;
  last_missed_on?: string | null;
}

/** One coach-order entry: the card and its one-line, non-shaming reason. */
export interface BoardCoachOrderEntry {
  task_id: string;
  reason: string;
}

export interface WhiteboardRead {
  /** The user-local day the read was resolved for, `YYYY-MM-DD`. */
  date: string;
  order_mode: BoardOrderMode;
  zones: BoardZones;
  counts: Record<BoardZone, number>;
  /** Present in coach mode; null/absent in mine mode. */
  coach_order?: BoardCoachOrderEntry[] | null;
  /**
   * The derived quota cards whose current period target is unmet (additive; the
   * board renders one note per quota in TODAY and none once met). Absent on a
   * pre-quota payload.
   */
  quotas?: QuotaCard[];
  /**
   * Recent Missed/owed evidence for recurring series (additive; TODAY renders
   * one muted line each, so a closed day keeps its story). Absent on an older
   * payload.
   */
  evidence?: BoardEvidence[];
}

/**
 * The board self-fetches its read, so a `tasks.whiteboard` View Reference only
 * carries an optional date. This is the documented exception to payload-driven
 * task views: the idle home has no Assistant payload to render from.
 */
export interface WhiteboardViewPayload extends Record<string, unknown> {
  date?: string;
}
