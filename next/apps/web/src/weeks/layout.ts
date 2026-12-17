// Pieces to rows. Pure, so the picture can be tested: a mistake here shows a day as taken when it isn't, or
// hides something that is.
//
// Each week is one CSS grid row: a label, five weekday tracks and a wide weekend. The weekend is split into
// Saturday and Sunday tracks whose widths follow what each day holds, so a blank Sunday stays visible as a
// dotted "nothing I know of" instead of being swallowed by Saturday's block. Its total width never changes,
// so the weekday columns line up down the page.
import { type Day, iso, num, type Piece, plus, type Range } from "days";

/** The weekend's share of the row, in weekday widths. */
export const WEEKEND = 5.4;
/** A blank weekend day: narrow, but always there. */
const EMPTY = 0.5;
/** The least a day with something on it gets. */
const ONE = 1.6;
/** Characters per weekday width, roughly, at the block's type size. */
const CHARS = 7;

export interface Box {
  /** Stable across renders and tries, so the same block can glide from one day to another. */
  id: string;
  kind: "span" | "part" | "empty";
  piece?: Piece;
  /** The days of this week the box covers. */
  from: Day;
  to: Day;
  /** CSS `grid-column` value. */
  col: string;
  /** Stacked lanes, when things share a day. */
  lane: number;
  lanes: number;
  /** The span carries on into the week before or after: square that end. */
  open: { start: boolean; end: boolean };
  /** Wide enough to carry its name. A single weekday cell is colour only. */
  named: boolean;
}

export interface Row {
  monday: Day;
  saturday: Day;
  /** Monday to Sunday. */
  days: Day[];
  /** CSS `grid-template-columns`, label first. */
  template: string;
  /** CSS `grid-column` for each of the five weekdays (blank cells and today's ring). */
  weekdayCol: string[];
  /** CSS `grid-column` of Saturday and of Sunday. */
  weekendCol: [string, string];
  boxes: Box[];
  /** Index of today in `days`, or -1. */
  today: number;
  /** Days with something drawn on them, Monday first: their "nothing I know of" dot is not drawn. */
  busy: boolean[];
  /** The most things stacked on one day: the row grows so each stays readable. */
  lanes: number;
  /** Money on its day (a bill, a pay, a balance read). Not drawn in the row: an opened week lists it, quietly. */
  money: Piece[];
}

/** Things that take no time and carry money (pay, rent, a balance) take no room in the weeks. */
const isMoney = (p: Piece) => p.item.hours === 0 && p.item.amount != null;
/** Drawn: everything that takes time. Money is listed in an opened week instead, and counts when a yes has a price. */
const drawn = (p: Piece) => p.state !== "lost" && !isMoney(p);

export function rows(pieces: Piece[], range: Range, tryingId?: string): Row[] {
  const out: Row[] = [];
  const shown = pieces.filter(drawn);
  const money = pieces.filter((p) => p.state !== "lost" && isMoney(p));
  for (let m = num(range.from); m <= num(range.to); m += 7) {
    const r = row(m, shown, range, tryingId);
    r.money = money
      .filter((p) => num(p.from) >= m && num(p.from) <= m + 6)
      .sort((a, b) => (a.from < b.from ? -1 : a.from > b.from ? 1 : a.key < b.key ? -1 : 1));
    out.push(r);
  }
  return out;
}

function row(m: number, pieces: Piece[], range: Range, tryingId?: string): Row {
  const days = Array.from({ length: 7 }, (_, i) => iso(m + i));
  const idx = (d: Day) => num(d) - m;
  const inRow = pieces.filter((p) => num(p.to) >= m && num(p.from) <= m + 6);
  const whole = inRow.filter((p) => p.item.hours == null);
  const parts = inRow.filter((p) => p.item.hours != null);

  // Spans, in lanes when they overlap (a clash).
  const spans = whole
    .map((p) => ({ p, a: Math.max(0, idx(p.from)), b: Math.min(6, idx(p.to)), lane: 0 }))
    .sort((x, y) => (x.p.item.id === tryingId ? 1 : 0) - (y.p.item.id === tryingId ? 1 : 0) || x.a - y.a);
  const laneEnds: number[] = [];
  for (const s of spans) {
    let lane = laneEnds.findIndex((end) => end < s.a);
    if (lane < 0) lane = laneEnds.length;
    laneEnds[lane] = s.b;
    s.lane = lane;
  }
  const covered = (d: number) => spans.some((s) => d >= s.a && d <= s.b);

  // Parts, grouped by day, biggest first so the long thing reads first.
  const byDay: Piece[][] = days.map(() => []);
  for (const p of parts) byDay[idx(p.from)]?.push(p);
  for (const list of byDay) list.sort((x, y) => (y.item.hours ?? 0) - (x.item.hours ?? 0) || (x.key < y.key ? -1 : 1));
  const tucked = byDay.some((list, d) => list.length > 0 && covered(d));
  const spanLanes = laneEnds.length;
  const lanes = Math.max(1, spanLanes + (tucked ? 1 : 0));

  // Weekend tracks: one per piece on that day, each as wide as its name needs, so "Shop hours" and
  // "Long run" both read on a phone instead of both being cut short.
  const [sat, sun] = [5, 6];
  const room = (title: string) => (Math.max(4, title.length) + 3) / CHARS;
  const tracks = (d: number): number[] => {
    if (covered(d)) {
      const own = spans.filter((s) => s.a <= d && s.b >= d && !(s.a <= 11 - d && s.b >= 11 - d));
      return [Math.max(ONE, ...own.map((s) => room(s.p.item.title) / (s.b - Math.max(s.a, 5) + 1)))];
    }
    const list = byDay[d] ?? [];
    return list.length ? list.map((p) => room(p.item.title)) : [EMPTY];
  };
  const bothEmpty = !covered(sat) && !covered(sun) && !byDay[sat]?.length && !byDay[sun]?.length;
  const satT = bothEmpty ? [1] : tracks(sat);
  const sunT = bothEmpty ? [1] : tracks(sun);
  const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
  const scale = WEEKEND / (sum(satT) + sum(sunT));
  const nSat = satT.length;
  const nSun = sunT.length;
  const fr = (w: number) => `minmax(0, ${Math.round(w * scale * 1000) / 1000}fr)`;
  const template = ["var(--wk-label)", "repeat(5, minmax(0, 1fr))", ...satT.map(fr), ...sunT.map(fr)].join(" ");
  const empty = (d: number) => !covered(d) && !byDay[d]?.length;

  // Grid lines: the label is line 1 to 2, Monday starts at 2.
  const start = (d: number) => (d < 5 ? d + 2 : d === sat ? 7 : 7 + nSat);
  const end = (d: number) => (d < 5 ? d + 3 : d === sat ? 7 + nSat : 7 + nSat + nSun);
  const col = (a: number, b: number) => `${start(a)} / ${end(b)}`;

  const boxes: Box[] = [];
  for (const s of spans) {
    const segment = num(s.p.from) < m;
    const base = s.p.item.id === tryingId ? `try:${s.p.item.id}` : s.p.key;
    boxes.push({
      id: segment ? `${base}#${iso(m)}` : base,
      kind: "span",
      piece: s.p,
      from: days[s.a] as Day,
      to: days[s.b] as Day,
      col: col(s.a, s.b),
      lane: s.lane,
      lanes,
      open: { start: num(s.p.from) < m, end: num(s.p.to) > m + 6 },
      named: s.b > s.a || s.a >= 5,
    });
  }
  byDay.forEach((list, d) => {
    const day = days[d] as Day;
    list.forEach((p, i) => {
      const id = p.item.id === tryingId ? `try:${p.item.id}` : p.key;
      const under = covered(d);
      const weekend = d >= 5;
      // Weekend parts sit side by side in their own tracks; weekday parts stack in the narrow cell.
      const c = weekend && !under ? `${start(d) + i} / ${start(d) + i + 1}` : col(d, d);
      const lane = under ? spanLanes : weekend ? 0 : i;
      const laneCount = under ? lanes : weekend ? 1 : list.length;
      boxes.push({
        id,
        kind: "part",
        piece: p,
        from: day,
        to: day,
        col: c,
        lane,
        lanes: laneCount,
        open: { start: false, end: false },
        named: weekend && !under,
      });
    });
  });
  // Blank weekend days are drawn, dotted: an empty Saturday is not a promise.
  if (bothEmpty) boxes.push(emptyBox(days[sat] as Day, days[sun] as Day, col(sat, sun)));
  else for (const d of [sat, sun]) if (empty(d)) boxes.push(emptyBox(days[d] as Day, days[d] as Day, col(d, d)));

  const t = num(range.today) - m;
  return {
    monday: iso(m),
    saturday: plus(iso(m), 5),
    days,
    template,
    weekdayCol: [0, 1, 2, 3, 4].map((d) => col(d, d)),
    weekendCol: [col(sat, sat), col(sun, sun)],
    boxes,
    today: t >= 0 && t < 7 ? t : -1,
    busy: days.map((_, d) => covered(d) || (byDay[d]?.length ?? 0) > 0),
    lanes: Math.max(1, ...boxes.map((b) => b.lanes)),
    money: [],
  };
}

const emptyBox = (from: Day, to: Day, col: string): Box => ({
  id: `empty:${from}`,
  kind: "empty",
  from,
  to,
  col,
  lane: 0,
  lanes: 1,
  open: { start: false, end: false },
  named: false,
});

/** The weekend header spans the same width as every row's weekend. */
export const headerTemplate = `var(--wk-label) repeat(5, minmax(0, 1fr)) minmax(0, ${WEEKEND}fr)`;
