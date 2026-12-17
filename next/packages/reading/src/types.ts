// Words to items. The device reads what it can by itself. Only when it isn't sure does a masked copy of the
// sentence go to Claude, and the person sees that copy, word for word, before and after it leaves.
import type { Day, Item } from "days";

/** An item the reader proposes. Nothing is saved until the person's weeks take it. */
export interface Proposed {
  item: Item;
  /** Set when the day was vague or missing: the screen asks "When?". */
  ask?: "when";
  /** ISO code when the sentence named a currency ("$2,000" is USD). Absent: the person's own currency. */
  currency?: string;
}

export interface Reading {
  proposed: Proposed[];
  /** Where it was read. "here" means nothing left the device. */
  read: "here" | "claude";
}

/** What the reader needs to know besides the words. */
export interface ReadContext {
  today: Day;
  /** The person's items, so "long runs till the race" can find its race. Only wants' titles ever leave, masked. */
  items: readonly Item[];
  /** Makes ids for new items. Defaults to `crypto.randomUUID`. */
  id?: () => string;
}

/** One stretch of the outgoing copy. Hidden stretches leave as a placeholder. */
export interface Segment {
  /** Exactly what leaves: the placeholder for a hidden stretch. */
  text: string;
  hidden: boolean;
  why?: "name" | "place" | "amount" | "number" | "contact" | "secret" | "you";
  /** What a hidden stretch stands for. Device only, for the screen and for tapping to show. */
  real?: string;
}

/** The only thing that ever leaves the device for Claude. Every string in it is already masked. */
export interface ReadRequest {
  code: string;
  today: Day;
  text: string;
  /** Titles of the person's wants, masked, so "long runs till the race" can find its race. */
  wants: { id: string; title: string }[];
}

/** What Claude may answer, checked by the Worker and again on the device. Placeholders are still in place. */
export interface ReadReply {
  items: WireItem[];
}

export interface WireItem {
  title: string;
  /** A want's id, or `new:0` for the first item of this same reply. */
  of: string | null;
  /** Exactly one of these three, or all null when the day is vague or missing. */
  span: { from: Day; to: Day | null } | null;
  weekly: { days: string | null; times: number | null; from: Day | null; until: Day | null } | null;
  monthly: { day: number; from: Day | null } | null;
  /** True when the sentence gives a time but too vaguely to place it ("mid-January", "soon"). */
  vague: boolean;
  /** null: whole days. 0: no time, such as a payment. */
  hours: number | null;
  flexible: boolean;
  /** Still being weighed ("maybe", "thinking of", "should I"), or already settled. */
  settled: boolean;
  /** A placeholder such as `[[AMT1]]`, never a figure. */
  amount: string | null;
  direction: "in" | "out" | null;
  /** The amount is money they have now ("I have [[AMT1]] in the bank"). */
  have: boolean;
  /** The amount is usual everyday spending per week ("I spend [[AMT1]] a week"). */
  everyday: boolean;
}

/**
 * code: the invite code was refused. limit: today's reads for this code are used up. blocked: the copy still held
 * something private, so it was not sent. long: more than 2 KB. unavailable: Claude or the server could not answer.
 * unreadable: an answer came back but did not pass the checks.
 */
export type ReadError = "code" | "limit" | "blocked" | "long" | "unavailable" | "unreadable";

/** The outcome of `read`: always with the copy that would leave, so the screen can show it. */
export type ReadResult =
  | { kind: "read"; reading: Reading; segments: Segment[] }
  /** The device could not read it and `send` was false: show `segments` and ask before sending. */
  | { kind: "unsent"; segments: Segment[] }
  | { kind: "error"; error: ReadError; segments: Segment[] };
