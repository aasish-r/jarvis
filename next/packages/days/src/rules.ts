// What moves, what loses its place and what the money says. Pure code: no clock, no network, no model.
// First version, ported from docs/vision/prototype/rules-sketch.js. Known gaps are listed in the README.
import { dayOfMonth, iso, lastOfMonth, monday, monthOf, num, weekday } from "./dates.ts";
import type { Day, Item, Money, Piece, Rule, Span, Verdict, Weeks } from "./types.ts";

type Occ = { item: Item; s: number; e: number; was: number; by?: Item; state: Piece["state"] };
export interface Range {
  today: Day;
  from: Day;
  to: Day;
}

const wantOf = (i: Item) => i.of ?? i.id;
export const ruleOf = (i: Item): Rule | null => (i.when && "rule" in i.when ? i.when.rule : null);
export const spanOf = (i: Item): Span | null => (i.when && "from" in i.when ? i.when : null);
const wholeDay = (i: Item) => i.hours == null;
const partDay = (i: Item) => i.hours != null && i.hours > 0;

function lastDay(item: Item, rule: Rule, byId: Map<string, Item>): number {
  if (rule.until) return num(rule.until);
  const want = item.of ? byId.get(item.of) : undefined;
  const date = want && spanOf(want);
  return date ? num(date.from) - 1 : Number.POSITIVE_INFINITY;
}

function occurrences(item: Item, byId: Map<string, Item>, a: number, b: number): Occ[] {
  const span = spanOf(item);
  if (span) {
    const s = num(span.from);
    const e = num(span.to ?? span.from);
    return e < a || s > b ? [] : [{ item, s, e, was: s, state: "stays" }];
  }
  const rule = ruleOf(item);
  if (!rule || rule.n) return [];
  const out: Occ[] = [];
  const end = Math.min(b, lastDay(item, rule, byId));
  for (let d = Math.max(a, num(rule.from)); d <= end; d++) {
    const on = rule.days
      ? (rule.days[weekday(d)] ?? "-") !== "-"
      : rule.at != null && dayOfMonth(d) === Math.min(rule.at, lastOfMonth(d));
    const day = iso(d);
    if (!on || rule.skip?.includes(day)) continue;
    const to = rule.moved?.[day];
    const at = to ? num(to) : d;
    out.push({ item, s: at, e: at, was: d, state: "stays" });
  }
  return out;
}

const piece = (o: Occ): Piece => ({
  key: `${o.item.id}@${iso(o.was)}`,
  item: o.item,
  want: wantOf(o.item),
  from: iso(o.s),
  to: iso(o.e),
  was: iso(o.was),
  state: o.state,
  ...(o.by ? { by: o.by } : {}),
});

/** Lay every settled item into the weeks, with an optional yes being tried on top. */
export function layOut(items: Item[], range: Range, trying?: Item): Weeks {
  const a = num(range.from);
  const b = num(range.to);
  const now = num(range.today);
  const byId = new Map([...items, ...(trying ? [trying] : [])].map((i) => [i.id, i]));
  const settled = items.filter((i) => i.yes && !i.have && i.id !== trying?.id);
  const all = settled.flatMap((i) => occurrences(i, byId, a, b));
  const tried = trying ? occurrences(trying, byId, a, b) : [];
  all.push(...tried);

  const whole = all.filter((o) => wholeDay(o.item));
  const cover = (d: number, o: Occ) =>
    whole.find((w) => w !== o && wantOf(w.item) !== wantOf(o.item) && d >= w.s && d <= w.e);
  const clash = trying
    ? whole.filter(
        (w) =>
          !tried.includes(w) &&
          wantOf(w.item) !== wantOf(trying) &&
          wholeDay(trying) &&
          tried.some((t) => w.s <= t.e && w.e >= t.s),
      )
    : [];

  const hit = all
    .filter((o) => partDay(o.item) && cover(o.s, o))
    .sort((x, y) => (y.item.hours ?? 0) - (x.item.hours ?? 0) || x.s - y.s || (x.item.id < y.item.id ? -1 : 1));
  for (const o of hit) {
    const by = cover(o.s, o)?.item;
    const open: number[] = [];
    if (o.item.flex) {
      const m = monday(o.s);
      for (let d = m; d < m + 7; d++) {
        if (d === o.s || d < now || cover(d, o)) continue;
        const own = all.some(
          (p) =>
            p !== o &&
            p.state !== "lost" &&
            p.item.hours !== 0 &&
            wantOf(p.item) === wantOf(o.item) &&
            d >= p.s &&
            d <= p.e,
        );
        if (!own) open.push(d);
      }
      open.sort((x, y) => Math.abs(x - o.s) - Math.abs(y - o.s) || x - y);
    }
    const to = open[0];
    o.by = by;
    if (to == null) o.state = "lost";
    else {
      o.state = "moved";
      o.s = o.e = to;
    }
  }
  return { pieces: all.map(piece), clash: clash.map(piece) };
}

/** From today to the day before the first income after the try is paid. Null when the try has no price. */
export function moneyFor(items: Item[], today: Day, trying: Item): Money | null {
  if (typeof trying.amount !== "number" || trying.amount >= 0) return null;
  const span = spanOf(trying);
  const payDay = trying.pay ?? span?.from;
  if (!payDay) return null;
  const byId = new Map(items.map((i) => [i.id, i]));
  const now = num(today);
  const pay = num(payDay);
  const month = monthOf(pay);
  const have = items.filter((i) => {
    const on = spanOf(i);
    return i.have && typeof i.amount === "number" && on && num(on.from) <= now && now - num(on.from) <= 7;
  });
  if (!have.length) return { kind: "unseen", month };

  const lines: { what: string; day: number; amount: number }[] = [
    { what: trying.title, day: pay, amount: trying.amount },
  ];
  for (const i of items) {
    if (!i.yes || i.have || i.id === trying.id || typeof i.amount !== "number") continue;
    for (const o of occurrences(i, byId, now, pay + 62)) {
      lines.push({ what: i.title, day: i.pay && spanOf(i) ? num(i.pay) : o.s, amount: i.amount });
    }
  }
  const income = lines.filter((l) => l.amount > 0 && l.day > pay).sort((x, y) => x.day - y.day)[0];
  if (!income) return { kind: "unseen", month };
  const end = income.day - 1;
  let left = have.reduce((s, i) => s + (i.amount as number), 0);
  let low = { left, what: "", day: now };
  for (const l of lines
    .filter((l) => l.day >= now && l.day <= end)
    .sort((x, y) => x.day - y.day || x.amount - y.amount)) {
    left += l.amount;
    if (left < low.left) low = { left, what: l.what, day: l.day };
  }
  if (low.left < 0) return { kind: "short", short: -low.left, on: iso(low.day), what: low.what };
  const usual = items.filter((i) => i.yes && Array.isArray(i.amount)).map((i) => i.amount as [number, number]);
  if (!usual.length) return { kind: "no-usual", month, left };
  const weeks = (end - now + 1) / 7;
  const sum = (k: 0 | 1) => Math.round(usual.reduce((s, u) => s + Math.abs(u[k]), 0) * weeks);
  const lo = sum(0);
  const hi = sum(1);
  if (left >= hi) return { kind: "fine", month, left };
  return { kind: left >= lo ? "tight" : "wont-hold", month, left, usual: [lo, hi], until: iso(end) };
}

const list = (names: string[]) => [...new Set(names)].join(" and ");

/** Try a yes. Nothing is written: call `accept` with the verdict to keep it. */
export function tryYes(items: Item[], trying: Item, range: Range): Verdict {
  const before = new Map(
    layOut(
      items.filter((i) => i.id !== trying.id),
      range,
    ).pieces.map((p) => [p.key, p]),
  );
  const weeks = layOut(items, range, trying);
  const changed = weeks.pieces.filter((p) => {
    const b = before.get(p.key);
    return p.want !== trying.id && b != null && (b.state !== p.state || b.from !== p.from);
  });
  const moved = changed.filter((p) => p.state === "moved");
  const lost = changed.filter((p) => p.state === "lost");
  const money = moneyFor(items, range.today, trying);
  const headline = weeks.clash.length
    ? `That’s ${list(weeks.clash.map((c) => c.item.title))}.`
    : money?.kind === "short"
      ? `Too soon. ${money.what || trying.title} won’t clear.`
      : lost.length
        ? `It fits. ${list(lost.map((p) => p.item.title))} ${new Set(lost.map((p) => p.item.id)).size > 1 ? "lose their" : "loses its"} place.`
        : moved.length
          ? `It fits. ${list(moved.map((p) => p.item.title))} moves.`
          : "It fits. Nothing I know of has to move.";
  return { trying, weeks, moved, lost, money, headline };
}

/** Keep a try: the new items, with what it moved or took written into the affected rules. Undo is the old list. */
export function accept(items: Item[], v: Verdict): Item[] {
  const changes = new Map<string, Piece[]>();
  for (const p of [...v.moved, ...v.lost]) changes.set(p.item.id, [...(changes.get(p.item.id) ?? []), p]);
  const next = items
    .filter((i) => i.id !== v.trying.id)
    .map((i): Item => {
      const ps = changes.get(i.id);
      if (!ps) return i;
      const rule = ruleOf(i);
      if (!rule) {
        const p = ps[0];
        return { ...i, when: !p || p.state === "lost" ? null : { from: p.from } };
      }
      const moved = { ...rule.moved };
      const skip = new Set(rule.skip);
      for (const p of ps) {
        if (p.state === "lost") {
          delete moved[p.was];
          skip.add(p.was);
        } else moved[p.was] = p.from;
      }
      return { ...i, when: { rule: { ...rule, moved, skip: [...skip].sort() } } };
    });
  return [...next, { ...v.trying, yes: true }];
}
