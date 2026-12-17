// What moves, what loses its place and what the money says. Pure code: no clock, no network, no model.
// The rules in plain words are in this package's README; keep the two in step.
import { iso, monday, num } from "./dates.ts";
import { moneyFor, moneyForEach, payDayOf } from "./money.ts";
import { type Occ, occurrences, partDay, ruleOf, spanOf, wantDate, wantOf, wholeDay } from "./occur.ts";
import type { Day, Item, Money, Piece, Squeeze, Verdict, Weeks } from "./types.ts";
import { headline, moneyHeadline } from "./words.ts";

export { ruleOf, spanOf } from "./occur.ts";

/** About how many waking hours of plans one day holds. A try that pushes a day past this is a collision. */
export const DAY_HOURS = 10;

export interface Range {
  today: Day;
  from: Day;
  to: Day;
}

/** The weeks being worked out: every stretch, plus indexes by day so each question is a lookup. */
interface Board {
  all: Occ[];
  tried: Occ[];
  clash: Occ[];
  byId: Map<string, Item>;
  /** Shown days, and the whole Monday-to-Sunday weeks around them that moves may use. */
  a0: number;
  b0: number;
  a: number;
  b: number;
  now: number;
  /** Whole-day stretches on each day. */
  whole: Map<number, Occ[]>;
  /** Hours of part-day plans on each day. */
  load: Map<number, number>;
  /** How many pieces of each want take time on each day. */
  own: Map<number, Map<string, number>>;
  /** Each want's date, looked up once. */
  dates: Map<string, number>;
}

function dateOf(bd: Board, want: string): number {
  let d = bd.dates.get(want);
  if (d === undefined) {
    d = wantDate(want, bd.byId);
    bd.dates.set(want, d);
  }
  return d;
}

const coverAt = (bd: Board, d: number, want: string): Occ | undefined => bd.whole.get(d)?.find((w) => w.want !== want);
const loadAt = (bd: Board, d: number): number => bd.load.get(d) ?? 0;
const ownAt = (bd: Board, d: number, want: string): boolean => (bd.own.get(d)?.get(want) ?? 0) > 0;

/** Count a stretch in, or (sign -1) out of, the day indexes. */
function mark(bd: Board, o: Occ, sign: 1 | -1) {
  const h = o.item.hours;
  if (h === 0) return;
  for (let d = Math.max(o.s, bd.a); d <= Math.min(o.e, bd.b); d++) {
    if (h != null) bd.load.set(d, loadAt(bd, d) + sign * h);
    const wants = bd.own.get(d) ?? new Map<string, number>();
    wants.set(o.want, (wants.get(o.want) ?? 0) + sign);
    bd.own.set(d, wants);
  }
}

function work(items: Item[], range: Range, trying?: Item): Board {
  const a0 = num(range.from);
  const b0 = num(range.to);
  const a = monday(a0);
  const b = monday(b0) + 6;
  const byId = new Map(items.map((i) => [i.id, i]));
  if (trying) byId.set(trying.id, trying);
  const all: Occ[] = [];
  for (const i of items) if (i.yes && !i.have && i.id !== trying?.id) all.push(...occurrences(i, byId, a, b));
  const tried = trying ? occurrences(trying, byId, a, b) : [];
  for (const t of tried) t.tried = true;
  all.push(...tried);

  const bd: Board = {
    all,
    tried,
    clash: [],
    byId,
    a0,
    b0,
    a,
    b,
    now: num(range.today),
    whole: new Map(),
    load: new Map(),
    own: new Map(),
    dates: new Map(),
  };
  for (const o of all) {
    if (wholeDay(o.item)) {
      for (let d = Math.max(o.s, a); d <= Math.min(o.e, b); d++) bd.whole.set(d, [...(bd.whole.get(d) ?? []), o]);
    }
    mark(bd, o, 1);
  }

  // A dated try is where the person put it: another want's whole day already there is a clash, never moved.
  const dated = trying && spanOf(trying) && trying.hours !== 0 ? tried : [];
  bd.clash = all.filter(
    (w) =>
      !w.tried &&
      wholeDay(w.item) &&
      w.want !== (trying ? wantOf(trying) : "") &&
      dated.some((t) => w.s <= t.e && w.e >= t.s),
  );

  // Part-day plans under a whole day of another want must give way. The past stays as it was.
  // A dated part-day try under one gives way too, so keeping it shows exactly what was tried.
  const going: Occ[] = [];
  const gone = new Set<Occ>();
  const leave = (o: Occ, by: Item) => {
    o.by = by;
    going.push(o);
    gone.add(o);
    mark(bd, o, -1);
  };
  for (const o of all) {
    if (!partDay(o.item) || o.s < bd.now) continue;
    const by = coverAt(bd, o.s, o.want);
    if (by) leave(o, by.item);
  }

  // A try that overfills a day pushes out what belongs to the want whose date is furthest away.
  for (const t of tried) {
    if (!partDay(t.item) || gone.has(t)) continue;
    for (let d = Math.max(t.s, bd.now); d <= t.e; d++) {
      if (loadAt(bd, d) <= DAY_HOURS) continue;
      const there = all
        .filter((o) => !o.tried && o.s === d && o.e === d && partDay(o.item) && !gone.has(o))
        .sort(
          (x, y) =>
            dateOf(bd, y.want) - dateOf(bd, x.want) ||
            (x.item.hours ?? 0) - (y.item.hours ?? 0) ||
            (x.item.id < y.item.id ? 1 : -1),
        );
      for (const o of there) {
        if (loadAt(bd, d) <= DAY_HOURS) break;
        leave(o, t.item);
      }
    }
  }

  // The want whose date is nearest chooses first; then bigger pieces, then earlier days.
  going.sort(
    (x, y) =>
      dateOf(bd, x.want) - dateOf(bd, y.want) ||
      (y.item.hours ?? 0) - (x.item.hours ?? 0) ||
      x.s - y.s ||
      (x.item.id < y.item.id ? -1 : x.item.id > y.item.id ? 1 : 0),
  );
  for (const o of going) {
    const to = o.item.flex ? openDay(bd, o) : undefined;
    if (to == null) o.state = "lost";
    else {
      o.state = "moved";
      o.s = o.e = to;
      mark(bd, o, 1);
    }
  }
  return bd;
}

/** The nearest day of the same Monday-to-Sunday week that is not past, not covered, not already holding
 * a piece of the same want, and has room for the hours. Earlier wins a tie. */
function openDay(bd: Board, o: Occ): number | undefined {
  const m = monday(o.s);
  const h = o.item.hours ?? 0;
  let best: number | undefined;
  for (let d = m; d < m + 7; d++) {
    if (d === o.s || d < bd.now || d < bd.a || d > bd.b) continue;
    if (coverAt(bd, d, o.want) || ownAt(bd, d, o.want) || loadAt(bd, d) + h > DAY_HOURS) continue;
    if (best == null || Math.abs(d - o.s) < Math.abs(best - o.s)) best = d;
  }
  return best;
}

const toPiece = (o: Occ): Piece => ({
  key: `${o.item.id}@${iso(o.was)}`,
  item: o.item,
  want: o.want,
  from: iso(o.s),
  to: iso(o.e),
  was: iso(o.was),
  state: o.state,
  ...(o.by ? { by: o.by } : {}),
});

/** Stretches on a shown day, where they are now. One moved just past the edge is still in `moved`. */
const visible = (bd: Board): Occ[] => bd.all.filter((o) => o.s <= bd.b0 && o.e >= bd.a0);

/** Lay every settled item into the weeks, with an optional yes being tried on top. */
export function layOut(items: Item[], range: Range, trying?: Item): Weeks {
  const bd = work(items, range, trying);
  return { pieces: visible(bd).map(toPiece), clash: bd.clash.map(toPiece) };
}

/** Open days, week by week, for a times-a-week rhythm: not past, not covered by another want's whole day,
 * not already holding a piece of its own want, and with room for its hours. */
function room(bd: Board, item: Item): Map<number, number> {
  const rule = ruleOf(item);
  const out = new Map<number, number>();
  if (!rule?.n) return out;
  const first = Math.max(num(rule.from), bd.a, bd.now);
  const last = Math.min(rule.until ? num(rule.until) : item.of ? wantDate(item.of, bd.byId) - 1 : bd.b, bd.b);
  const h = item.hours ?? 0;
  for (let m = monday(first); m <= last; m += 7) {
    if (m + 6 < bd.a0 || m > bd.b0) continue;
    let n = 0;
    for (let d = Math.max(m, first); d <= Math.min(m + 6, last); d++) {
      if (coverAt(bd, d, wantOf(item)) || ownAt(bd, d, wantOf(item))) continue;
      if (item.hours == null ? loadAt(bd, d) > 0 : loadAt(bd, d) + h > DAY_HOURS) continue;
      n++;
    }
    out.set(m, n);
  }
  return out;
}

/** Times-a-week rhythms, with each week's open days, for showing "that week has room for 2" at any time. */
export function roomIn(items: Item[], range: Range, trying?: Item): Squeeze[] {
  const bd = work(items, range, trying);
  return items
    .filter((i) => i.yes && !i.have && i.id !== trying?.id && ruleOf(i)?.n)
    .flatMap((item) => [...room(bd, item)].map(([m, n]) => ({ item, week: iso(m), room: n })));
}

/** The whole try, with the money worked out by the caller when it can be shared. `full: false` skips
 * building every piece of the weeks, for callers that only need what changed. */
function judge(items: Item[], trying: Item, range: Range, money?: Money | null, full = true): Verdict {
  // Compared with the weeks without this item, so a new date for something already there shows its whole cost.
  const without = items.some((i) => i.id === trying.id)
    ? items.map((i) => (i.id === trying.id ? { ...i, yes: false } : i))
    : items;
  const b0 = work(without, range);
  const b1 = work(items, range, trying);
  // Every stretch in the whole weeks around the range, so a piece pushed in from just past the edge is
  // counted as changed and kept.
  const key = (o: Occ) => `${o.item.id}@${o.was}`;
  const before = new Map(b0.all.map((o) => [key(o), o]));
  const after = new Map(b1.all.map((o) => [key(o), o]));

  const moved: Piece[] = [];
  const lost: Piece[] = [];
  for (const [k, o] of after) {
    const b = before.get(k);
    if (o.item.id === trying.id || !b || (b.state === o.state && b.s === o.s)) continue;
    if (o.state === "moved") moved.push(toPiece(o));
    else if (o.state === "lost") lost.push(toPiece(o));
  }

  // A want's date decides how long its rhythms run, so a new date gives up or gains pieces.
  const want = wantOf(trying);
  const ofWant = (o: Occ) => o.want === want && o.item.id !== trying.id && o.state !== "lost";
  const givesUp = [...before].filter(([k, o]) => ofWant(o) && !after.has(k)).map(([, o]) => toPiece(o));
  const gains = [...after].filter(([k, o]) => ofWant(o) && !before.has(k)).map(([, o]) => toPiece(o));
  const pieces = full ? visible(b1).map(toPiece) : [];

  const squeezed: Squeeze[] = [];
  for (const item of items) {
    const n = ruleOf(item)?.n;
    if (!n || !item.yes || item.have || item.id === trying.id) continue;
    const was = room(b0, item);
    for (const [m, r] of room(b1, item)) {
      if (r < n && r < (was.get(m) ?? Number.POSITIVE_INFINITY)) squeezed.push({ item, week: iso(m), room: r });
    }
  }

  const cash = money === undefined ? moneyFor(items, range.today, trying) : money;
  const pay = payDayOf(trying, range.today);
  const clash = b1.clash.map(toPiece);
  return {
    trying,
    weeks: { pieces, clash },
    moved,
    lost,
    money: cash,
    // A price with no day moves nothing: the line is what the money says.
    headline:
      trying.when === null && cash && pay
        ? moneyHeadline(cash, pay, range.today)
        : headline({ clash, money: cash, moved, lost, squeezed, givesUp, gains }),
    squeezed,
    givesUp,
    gains,
    ...(pay && !trying.pay && pay !== spanOf(trying)?.from ? { pays: pay } : {}),
  };
}

/** Try a yes. Nothing is written: call `accept` with the verdict to keep it. */
export function tryYes(items: Item[], trying: Item, range: Range): Verdict {
  return judge(items, trying, range);
}

/** Keep a try: the new items, with what it moved or took written into the affected items. Undo is the old
 * list, which is never changed. A booking's pay day is written down, so the money stays where it was tried. */
export function accept(items: Item[], v: Pick<Verdict, "trying" | "moved" | "lost" | "pays">): Item[] {
  const changes = new Map<string, Piece[]>();
  for (const p of [...v.moved, ...v.lost]) changes.set(p.item.id, [...(changes.get(p.item.id) ?? []), p]);
  const kept: Item = { ...v.trying, yes: true, ...(v.pays && !v.trying.pay ? { pay: v.pays } : {}) };
  let placed = false;
  const next = items.map((i): Item => {
    if (i.id === v.trying.id) {
      placed = true;
      return kept;
    }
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
  return placed ? next : [...next, kept];
}

/** One weekend the yes being held could go on, and what it would cost there. No score, no order of merit. */
export type Weekend = Omit<Verdict, "weeks"> & {
  from: Day;
  to: Day;
  /** Whole-day plans of other wants already on those days. */
  clash: Piece[];
};

/**
 * Put the yes on every weekend in range at once, so a screen can show each weekend's cost while a finger
 * drags. Each stretch is `days` long (default: the item's own length, else Friday to Sunday) and ends on
 * a Sunday. Only weekends that start today or later are offered. A weekend's `trying` carries its dates,
 * so `accept(items, weekend)` keeps it, and `tryYes(items, weekend.trying, range)` gives its full weeks.
 * Fast because a try only changes the weeks it touches: each weekend is worked out on those weeks alone.
 */
export function everyWeekend(items: Item[], trying: Item, range: Range, days?: number): Weekend[] {
  const span = spanOf(trying);
  const own = span ? num(span.to ?? span.from) - num(span.from) + 1 : 3;
  const len = Math.max(1, Math.round(days ?? own));
  const a0 = Math.max(num(range.from), num(range.today));
  const b0 = num(range.to);
  // A want whose pieces hang on its date changes weeks far from the weekend, so it needs the whole range.
  const wide = items.some((i) => i.of === trying.id);
  const tries: { from: number; sun: number; t: Item }[] = [];
  for (let sun = monday(a0 + len - 1) + 6; sun <= b0; sun += 7) {
    const from = sun - len + 1;
    if (from < a0) continue;
    tries.push({ from, sun, t: { ...trying, when: { from: iso(from), to: iso(sun) } } });
  }
  // The money looks as far as each weekend's trip, so it is worked out per weekend from one reading of the money.
  const money = moneyForEach(
    items,
    range.today,
    tries.map((x) => x.t),
  );
  const out: Weekend[] = [];
  tries.forEach(({ from, sun, t }, k) => {
    const sub: Range = wide
      ? range
      : { today: range.today, from: iso(Math.max(monday(from), num(range.from))), to: iso(sun) };
    const { weeks, ...v } = judge(items, t, sub, money[k] ?? null, false);
    out.push({ ...v, from: iso(from), to: iso(sun), clash: weeks.clash });
  });
  return out;
}
