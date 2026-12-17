// The app's small decisions, kept pure so they can be tested: a mistake here loses an edit, paints two wants
// the same colour, or reads a file as the wrong kind.
import { type Day, HUES, type Hue, type Item, layOut, moneyFor, num, plus, type Range, type Verdict } from "days";
import { isPurchase } from "../weeks/cost.ts";
import { dayWords, short } from "../weeks/words.ts";

/** New wants get the colour fewest of the others have, so neighbours rarely match. */
export function withHues(fresh: Item[], items: readonly Item[]): Item[] {
  const used = new Map<Hue, number>(HUES.map((h) => [h, 0]));
  for (const i of items) if (i.hue) used.set(i.hue, (used.get(i.hue) ?? 0) + 1);
  return fresh.map((i) => {
    if (i.hue || i.of != null || i.have || (i.hours === 0 && !isPurchase(i))) return i;
    const hue = [...used].sort((a, b) => a[1] - b[1])[0]?.[0] ?? "teal";
    used.set(hue, (used.get(hue) ?? 0) + 1);
    return { ...i, hue };
  });
}

/** What changed here since `base`, laid over what the keep sent back. Last edit on this device wins. */
export function rebase(base: Item[], now: Item[], got: Item[]): Item[] {
  if (base === now) return got;
  const before = new Map(base.map((i) => [i.id, i]));
  const here = new Set(now.map((i) => i.id));
  const out = new Map(got.map((i) => [i.id, i]));
  for (const i of now) if (before.get(i.id) !== i) out.set(i.id, i);
  for (const i of base) if (!here.has(i.id)) out.delete(i.id);
  return [...out.values()];
}

/** Does trying this show anything worth deciding on: something moves, something is lost, or it has a price. */
export const costs = (v: Verdict) =>
  v.moved.length > 0 || v.lost.length > 0 || v.weeks.clash.length > 0 || v.money != null;

/** Which kind of file this is, from its first few lines. */
export function sniff(text: string): "ics" | "mbox" | "eml" | "csv" {
  const head = text.slice(0, 4000);
  if (/BEGIN:VCALENDAR/i.test(head)) return "ics";
  if (/^From \S+.*\d{4}\s*$/m.test(head.slice(0, 400))) return "mbox";
  if (/^(received|from|subject|date|mime-version|return-path|delivered-to|message-id):/im.test(head)) return "eml";
  return "csv";
}

/** Money with no block of its own: a bill, a pay, a balance, a usual week. It counts when a yes has a price. */
export const isMoney = (i: Item): boolean =>
  !isPurchase(i) && (Boolean(i.have) || Array.isArray(i.amount) || (i.hours === 0 && i.amount != null));

/**
 * The one thing worth knowing about the next two weeks, or null when there isn't one. In this order: two wants on
 * the same day, a plan that lost its place, money that runs short or gets tight before the next pay. Never a
 * score, and a quiet fortnight says nothing at all.
 */
export function worthKnowing(items: Item[], range: Range): string | null {
  const { today } = range;
  const end = plus(today, 13);
  const soon = (d: Day) => d >= today && d <= end;
  const weeks = layOut(items, range);
  const named = (want: string) => items.find((i) => i.id === want)?.title ?? "";

  // Two wants that each take a whole day, on the same day.
  const whole = weeks.pieces.filter(
    (p) => p.state !== "lost" && p.item.hours == null && p.to >= today && p.from <= end,
  );
  let meet: { a: string; b: string; day: Day } | null = null;
  for (const [i, x] of whole.entries())
    for (const y of whole.slice(i + 1)) {
      if (x.want === y.want) continue;
      // Days compared as numbers: the first day both cover, from today on, and the last.
      const first = Math.max(num(x.from), num(y.from), num(today));
      const last = Math.min(num(x.to), num(y.to));
      const day = plus(today, first - num(today));
      if (first > last || day > end || (meet && day >= meet.day)) continue;
      meet = { a: named(x.want) || x.item.title, b: named(y.want) || y.item.title, day };
    }
  if (meet) return `${meet.a} and ${meet.b} meet on ${dayWords(meet.day)}.`;

  const lost = weeks.pieces.find((p) => p.state === "lost" && soon(p.was));
  if (lost) return `${lost.item.title} on ${dayWords(lost.was)} has no place now.`;

  // What the money says with nothing new tried: a payment of almost nothing, today (no price, no answer).
  const probe: Item = {
    id: "worth-knowing",
    of: null,
    title: "",
    when: { from: today },
    hours: 0,
    yes: true,
    amount: -1,
  };
  const m = moneyFor(items, today, probe);
  if (m?.kind === "short" && num(m.on) <= num(end))
    return m.what ? `${m.what} won’t clear on ${short(m.on)}.` : `Money runs short around ${short(m.on)}.`;
  if (m?.kind === "tight" && num(m.until) <= num(plus(end, 14))) return `Money is tight until ${short(m.until)}.`;
  return null;
}

const MONTH =
  "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?";
const WEEKDAY = "(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?";
const DATED = new RegExp(
  `\\s*\\b(?:on\\s+)?(?:(?:this|next)\\s+)?(?:${WEEKDAY}\\b,?\\s*)?(?:(?:the\\s+)?\\d{1,2}(?:st|nd|rd|th)?\\s+(?:of\\s+)?(?:${MONTH})\\b|(?:${MONTH})\\s+\\d{1,2}(?:st|nd|rd|th)?\\b|${WEEKDAY}\\b)`,
  "gi",
);

/**
 * A title the person typed, without the day in it, once that day has been placed by hand: "Mum hospital checkup
 * tuesday 12 january" on Tue 12 Jan is "Mum hospital checkup". Left as it was if nothing would be left.
 */
export function withoutDate(title: string): string {
  const t = title
    .replace(DATED, "")
    .replace(/[\s,;:-]+$/, "")
    .trim();
  return t.length >= 2 ? t : title;
}
