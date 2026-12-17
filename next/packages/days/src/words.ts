// The one line at the top of the sheet. Titles can be singular ("Long run") or plural ("Shop hours"), so
// no verb ever has to agree with one: "Long run on Wednesday", "no place for Shop hours".
import { MONTHS, num, WEEKDAYS, weekday } from "./dates.ts";
import type { Day, Money, Piece, Squeeze } from "./types.ts";

/** Headlines stay short enough to read at a glance on a phone. */
export const HEADLINE_MAX = 60;

const titles = (ps: { item: { title: string } }[]) => [...new Set(ps.map((p) => p.item.title))];
const list = (names: string[]) =>
  names.length < 2 ? (names[0] ?? "") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
const fits = (s: string) => s.length <= HEADLINE_MAX;
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** "Wednesday", "Wednesdays", or null when the pieces land on different weekdays. */
function sameWeekday(days: string[]): string | null {
  const names = new Set(days.map((d) => WEEKDAYS[weekday(num(d))]));
  if (names.size !== 1) return null;
  const [name] = names;
  return new Set(days).size > 1 ? `${name}s` : (name ?? null);
}

/** "1 fewer Saturday", "2 more Saturdays", "3 fewer days". */
function howMany(days: string[], word: string): string {
  const unique = [...new Set(days)];
  const names = new Set(unique.map((d) => WEEKDAYS[weekday(num(d))]));
  const [one] = names.size === 1 ? names : ["day"];
  return `${unique.length} ${word} ${one}${unique.length > 1 ? "s" : ""}`;
}

const times = (n: number) => (n === 1 ? "once" : n === 2 ? "twice" : `${n} times`);

function moveClauses(moved: Piece[], instead: boolean): string[] {
  return titles(moved).map((t) => {
    const days = moved.filter((p) => p.item.title === t).map((p) => p.from);
    const day = sameWeekday(days);
    return day ? `${t} on ${day}${instead ? " instead" : ""}` : `${t} on other days`;
  });
}

function squeezeClauses(squeezed: Squeeze[]): string[] {
  return titles(squeezed).map((t) => {
    const weeks = squeezed.filter((s) => s.item.title === t);
    if (weeks.length > 1) return `less room for ${t} in ${weeks.length} weeks`;
    const room = (weeks[0] as Squeeze).room;
    return room === 0 ? `that week has no room for ${t}` : `that week has room for ${t} ${times(room)}`;
  });
}

function wantClauses(givesUp: Piece[], gains: Piece[]): string[] {
  const say = (ps: Piece[], word: string) =>
    titles(ps).map((t) => {
      const days = ps.filter((p) => p.item.title === t).map((p) => p.was);
      return `${howMany(days, word)} for ${t}`;
    });
  return [...say(givesUp, "fewer"), ...say(gains, "more")];
}

export interface Said {
  clash: Piece[];
  money: Money | null;
  moved: Piece[];
  lost: Piece[];
  squeezed: Squeeze[];
  givesUp: Piece[];
  gains: Piece[];
}

/** The one line. Always under `HEADLINE_MAX` characters, never a score, never "free". */
export function headline(v: Said): string {
  if (v.clash.length) {
    const names = titles(v.clash);
    const tries = [
      `That’s ${list(names)}.`,
      ...(names.length > 1 ? [`That’s ${names[0]} and ${names.length - 1} more.`] : []),
    ];
    for (const s of tries) if (fits(s)) return s;
    return "That’s already spoken for.";
  }
  if (v.money?.kind === "short") {
    const what = v.money.what;
    const s = what ? `Too soon. ${what} won’t clear.` : "Too soon. Money runs short before payday.";
    return fits(s) ? s : "Too soon. Not everything clears before payday.";
  }
  const parts = (instead: boolean) => [
    ...moveClauses(v.moved, instead),
    ...(v.lost.length ? [`no place for ${list(titles(v.lost))}`] : []),
    ...wantClauses(v.givesUp, v.gains),
    ...squeezeClauses(v.squeezed),
  ];
  const all = parts(true);
  if (!all.length) return "It fits. Nothing I know of has to move.";
  for (const p of [all, parts(false)]) {
    const s = `It fits. ${cap(p.join("; "))}.`;
    if (fits(s)) return s;
  }
  const n = new Set([...v.moved, ...v.lost, ...v.givesUp, ...v.gains, ...v.squeezed].map((p) => p.item.id)).size;
  return n === 1 ? "It fits, but one thing changes." : `It fits, but ${n} things change.`;
}

/**
 * The one line for a price with no day ("a scooter, 95k"): nothing moves, so the line is what the money says. It is
 * paid on `pay` (today, unless the item says otherwise). Plain words, no figures: the money bar shows those.
 */
export function moneyHeadline(m: Money, pay: Day, today: Day): string {
  const when =
    pay === today
      ? "Paid today"
      : `Paid ${Number(pay.slice(8, 10))} ${MONTHS[Number(pay.slice(5, 7)) - 1]?.slice(0, 3)}`;
  const say = (s: string, shorter: string) => (fits(s) ? s : shorter);
  switch (m.kind) {
    case "short":
      return say(
        m.what ? `Too soon. ${m.what} won’t clear.` : "Too soon. Money runs short before payday.",
        "Too soon. Not everything clears before payday.",
      );
    case "wont-hold":
      return `${when}, money runs short before payday.`;
    case "tight":
      return `${when}, it fits only if spending stays light.`;
    case "fine":
      return `${when}, it fits, even with your usual spending.`;
    case "no-usual":
      return `${when}, it clears; your usual spending isn’t known.`;
    case "unseen":
      return say(`${when}: I can’t see ${m.month}’s money yet.`, "I can’t see that month’s money yet.");
  }
}
