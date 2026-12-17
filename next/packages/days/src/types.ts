// One kind of item. A want, a piece of a want and a dated event are the same record; only `when` differs.
// This shape is what the encrypted vault will hold later, so change it with care.

/** A calendar day, `YYYY-MM-DD`, in the person's own timezone. */
export type Day = string;

/** One or more whole days. `to` is included and defaults to `from`. */
export interface Span {
  from: Day;
  to?: Day;
}

/** Something that repeats. Exactly one of `days`, `at` and `n` is set. */
export interface Rule {
  /** Weekdays, Monday first, `-` for off: `-----S-` is every Saturday. */
  days?: string;
  /** Day of the month. 31 means the last day. */
  at?: number;
  /** Times a week, on no fixed day. */
  n?: number;
  from: Day;
  /** Defaults to the day before its want's date. */
  until?: Day;
  /** Occurrences that found another day: original day to new day. */
  moved?: Record<Day, Day>;
  /** Occurrences that lost their place. */
  skip?: Day[];
}

export type When = Span | { rule: Rule } | null;

export interface Item {
  id: string;
  /** The want this is a piece of. `null` means it is a want itself. */
  of: string | null;
  title: string;
  /** Colour slot, on wants only. Pieces take their want's colour. */
  hue?: Hue;
  /** `null`: no day yet. */
  when: When;
  /** Absent or null: takes the whole day. 0: takes no time. Otherwise it takes part of the day. */
  hours?: number | null;
  /** May move to another day of the same Monday to Sunday week. */
  flex?: boolean;
  /** Already spoken for. `false`: still being weighed. */
  yes: boolean;
  /** Money in (+) or out (-), or a weekly range [low, high] of everyday spending. Never leaves the device. */
  amount?: number | [number, number];
  /** The amount is a balance read on `when.from`. */
  have?: boolean;
  /** The day the money moves, if not the day it happens. */
  pay?: Day;
  /** What this rests on, so a screen can always answer "how do you know?". Absent: the person put it there by hand. */
  basis?: Basis;
}

export interface Basis {
  kind: "said" | "mail" | "calendar" | "file";
  /** Plain words: "HDFC alert", "IndiGo booking", "your sentence". Never a whole message. */
  note: string;
  on: Day;
  /** Stable id from the source, so reading the same thing twice never doubles it. */
  ref?: string;
  /** Where it came from before a hand changed it. Its title is still not something the person typed. */
  born?: "mail" | "calendar" | "file";
}

export const HUES = ["teal", "amber", "coral", "violet", "green", "pink"] as const;
export type Hue = (typeof HUES)[number];

/** One item on one stretch of days. */
export interface Piece {
  /** Stable across a try, so a screen can animate the same block from one day to another. */
  key: string;
  item: Item;
  /** The want it belongs to (its own id when it is a want). */
  want: string;
  from: Day;
  to: Day;
  /** Where it was before anything moved it. */
  was: Day;
  state: "stays" | "moved" | "lost";
  /** What pushed it, when moved or lost. */
  by?: Item;
}

export interface Weeks {
  pieces: Piece[];
  /** Whole days already taken by another want. Nothing is moved for these. */
  clash: Piece[];
}

/** What the money says about one try. `null` on a verdict means money has no part in it. `month` is the month it
 * speaks for and `until` the last day it looks at: the day before the money coming in after the try is paid, or,
 * for a trip after that, the day before the money coming in after the trip starts. */
export type Money =
  | { kind: "unseen"; month: string }
  | { kind: "no-usual"; month: string; left: number; until?: Day }
  | { kind: "short"; short: number; on: Day; what: string }
  | { kind: "tight" | "wont-hold"; month: string; left: number; usual: [number, number]; until: Day }
  | { kind: "fine"; month: string; left: number; until?: Day };

/** A week where a times-a-week rhythm no longer has as many open days as it needs. */
export interface Squeeze {
  item: Item;
  /** The Monday of that week. */
  week: Day;
  /** Open days left that week, fewer than `rule.n`. */
  room: number;
}

export interface Verdict {
  trying: Item;
  weeks: Weeks;
  /** Only what this try changed, not what was already moved or lost before it. */
  moved: Piece[];
  lost: Piece[];
  money: Money | null;
  /** The one line at the top of the sheet. */
  headline: string;
  /** Weeks this try leaves with too little room for a times-a-week rhythm. */
  squeezed?: Squeeze[];
  /** Trying a new date for something already there: pieces of its want that no longer happen. */
  givesUp?: Piece[];
  /** ...and pieces of its want that now happen that did not before. */
  gains?: Piece[];
  /** The day the try's money would move, when the item does not say: a booking is paid when it is made. */
  pays?: Day;
}
