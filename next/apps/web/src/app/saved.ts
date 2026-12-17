// What this browser keeps, in one record, and the log behind "What leaves this device". The log is built
// from what the app really did, so the list it shows can't drift from the truth.
import type { Day, Item } from "days";
import type { Segment } from "reading";
import { itemsOf } from "vault";
import { get, set } from "./db.ts";

/** What came of a sentence that left for Claude. Recorded as it leaves, then updated when the answer comes. */
export type Outcome =
  /** On its way: no answer yet. A page closed now leaves it at this, which is still true: it left. */
  | "waiting"
  /** Claude answered and it became things in the weeks. */
  | "used"
  /** Claude read it and found nothing to add. */
  | "nothing"
  /** Claude read it, but its answer broke the rules, so nothing was used. */
  | "unused"
  /** Our server stopped it before Claude: a wrong invite, the day's limit, too long, or something showing. */
  | "stopped"
  /** No answer came back. It may or may not have reached Claude. */
  | "lost";

/** One sentence that left for Claude: exactly the copy that left, placeholders and all. */
export interface Sent {
  /** When it left, ms. Names the entry, so the answer can find it. */
  at?: number;
  on: Day;
  outcome?: Outcome;
  /** The sentence as it left, stretch by stretch. No real values: only what Claude saw. */
  segments: Pick<Segment, "text" | "hidden" | "why">[];
  /** The names of the person's wants that went with it, covered the same way. */
  wants: string[];
  /** Items it gave, so each can show what left for it. */
  ids: string[];
}

/** One time mail, a calendar or a file was read on this device. */
export interface Brought {
  on: Day;
  from: "google" | "file";
  looked: number;
  used: number;
}

export interface Saved {
  v: 1;
  /** sample: Meera's weeks, nothing of the person's yet. own: theirs. */
  mode: "sample" | "own";
  items: Item[];
  /** Where starting is up to: what they want, then what else is coming. Null once started. */
  step: "want" | "else" | null;
  currency?: string;
  /** From the invite link. Lets this device ask Claude and make a keep. */
  invite?: string;
  sent: Sent[];
  brought: Brought[];
  /** A keep was made or opened on this device. */
  kept?: boolean;
  /** How: made here, or opened from someone's link (whoever sent it holds the same code). */
  keptFrom?: "made" | "link";
  /**
   * The code of the keep this list came from or was sent to. The list and the keep are stored apart, so this is what
   * says they belong together: a list that followed other weeks is never sent to this keep.
   */
  follows?: string;
  /** Typed things being weighed before they join the weeks, first one on show. A reload brings them back. */
  queue?: Item[];
  /** A yes put on a weekend and not yet answered: the item and the Saturday (null: a price weighed on its own). */
  tried?: { id: string; sat: Day | null } | null;
  /** The item waiting for "When?", and whether it is there because it couldn't be read. */
  asking?: { id: string; unread?: boolean } | null;
}

const KEY = "saved";

export const fresh = (): Saved => ({ v: 1, mode: "sample", items: [], step: "want", sent: [], brought: [] });

export async function load(): Promise<Saved> {
  try {
    const s = await get<Saved>(KEY);
    if (s && s.v === 1 && Array.isArray(s.items)) return { ...fresh(), ...s };
  } catch {
    // Storage is off or broken: start as a first visit. Nothing is lost that was ever saved here.
  }
  return fresh();
}

export async function save(s: Saved): Promise<boolean> {
  try {
    await set(KEY, s);
    return true;
  } catch {
    return false;
  }
}

/** "Save a copy": everything the person typed or brought in, as a file only they hold. */
export function copyOf(s: Saved): Blob {
  const body = { jarvis: 1, saved: new Date().toISOString(), items: s.items, currency: s.currency };
  return new Blob([JSON.stringify(body, null, 2)], { type: "application/json" });
}

/** "Open a copy". Null when the file is not one of ours. */
export function readCopy(text: string): { items: Item[]; currency?: string } | null {
  try {
    const j = JSON.parse(text) as { jarvis?: unknown; items?: unknown; currency?: unknown };
    if (j.jarvis !== 1 || !Array.isArray(j.items)) return null;
    // The same check a keep's items get: each rebuilt from known fields, anything malformed left out.
    const { items } = itemsOf(j.items);
    return { items, currency: typeof j.currency === "string" ? j.currency : undefined };
  } catch {
    return null;
  }
}
