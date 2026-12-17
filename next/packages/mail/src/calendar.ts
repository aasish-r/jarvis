// Calendar files (.ics) and calendar instances to event facts. A repeating event stays one rhythm, not dozens
// of copies, and an occurrence that was moved or cancelled is written into it, the way the rules expect.

import type { Day } from "days";
import { iso, num } from "days";
import { localDay } from "./eml.ts";
import type { Fact } from "./types.ts";

type Event = Extract<Fact, { kind: "event" }>;
const LETTERS = "MTWTFSS";
const WD = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"];
const weekday = (d: Day) => (new Date(`${d}T00:00Z`).getUTCDay() + 6) % 7;
const daysString = (set: Set<number>) =>
  LETTERS.split("")
    .map((l, i) => (set.has(i) ? l : "-"))
    .join("");
/** Hours as a person would say them: quarter hours, at least a quarter. */
const quarter = (h: number) => Math.max(0.25, Math.round(h * 4) / 4);

export interface Occurrence {
  ref: string;
  /** The series it belongs to, when it repeats. */
  series?: string;
  title: string;
  from: Day;
  to: Day;
  hours: number | null;
  /** The day it was meant to be on, when it was moved. */
  was?: Day;
}

/**
 * Instances of repeating events, folded back into rhythms: weekly on the same weekdays, or monthly on the same
 * day. A missing week becomes a skip, a moved one a skip plus a one-off. Anything irregular stays one-offs.
 * `to` is the last day that was looked at: a series that runs to it has no end that we know of.
 */
export function foldSeries(list: Occurrence[], source: string, on: Day, to: Day): Fact[] {
  const out: Fact[] = [];
  const single = (o: Occurrence): Event => ({
    kind: "event",
    ref: o.ref,
    on,
    source,
    title: o.title,
    from: o.from,
    to: o.to,
    hours: o.hours,
  });
  const groups = new Map<string, Occurrence[]>();
  for (const o of list) {
    if (!o.series) out.push(single(o));
    else groups.set(o.series, [...(groups.get(o.series) ?? []), o]);
  }
  for (const [series, g] of groups) {
    const sorted = [...g].sort((a, b) => num(a.was ?? a.from) - num(b.was ?? b.from));
    const meant = sorted.map((o) => o.was ?? o.from);
    const firstDay = meant[0] as Day;
    const lastDay = meant.at(-1) as Day;
    const hours = mostCommon(sorted.map((o) => o.hours));
    const title = mostCommon(sorted.map((o) => o.title)) ?? "";
    const oneDay = sorted.every((o) => o.from === o.to);
    const fits = (o: Occurrence) => o.hours === hours && o.title === title && o.from === (o.was ?? o.from);
    const until = num(lastDay) >= num(to) - 7 ? undefined : lastDay;
    let folded = false;
    if (sorted.length >= 3 && oneDay) {
      const wd = new Set(meant.map(weekday));
      const expected: Day[] = [];
      for (let d = num(firstDay); d <= num(lastDay); d++) if (wd.has(weekday(iso(d)))) expected.push(iso(d));
      const kept = new Set(sorted.filter(fits).map((o) => o.from));
      if (wd.size <= 5 && sorted.length >= expected.length * 0.75) {
        out.push({
          kind: "event",
          ref: series,
          on,
          source,
          title,
          from: firstDay,
          to: firstDay,
          hours,
          repeats: { days: daysString(wd), ...(until ? { until } : {}), ...skips(expected, kept) },
        });
        folded = true;
      } else {
        const dom = new Set(meant.map((d) => Number(d.slice(8, 10))));
        const gaps = meant.slice(1).map((d, i) => num(d) - num(meant[i] as Day));
        if (dom.size === 1 && gaps.every((x) => x >= 28 && x <= 31)) {
          const at = [...dom][0] as number;
          out.push({
            kind: "event",
            ref: series,
            on,
            source,
            title,
            from: firstDay,
            to: firstDay,
            hours,
            repeats: { at, ...(until ? { until } : {}), ...skips(meant, kept) },
          });
          folded = true;
        }
      }
      if (folded) {
        for (const o of sorted) if (!fits(o)) out.push(single(o));
        continue;
      }
    }
    for (const o of sorted) out.push(single(o));
  }
  return out;
}

function skips(expected: Day[], kept: Set<Day>): { skip?: Day[] } {
  const skip = expected.filter((d) => !kept.has(d));
  return skip.length ? { skip } : {};
}

function mostCommon<T>(xs: T[]): T {
  const counts = new Map<T, number>();
  for (const x of xs) counts.set(x, (counts.get(x) ?? 0) + 1);
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] as T;
}

// --- .ics ----------------------------------------------------------------------------------------------------

interface Prop {
  name: string;
  params: Record<string, string>;
  value: string;
}

function props(block: string[]): Prop[] {
  return block.flatMap((line) => {
    const m = /^([A-Za-z0-9-]+)((?:;[^:;]+=(?:"[^"]*"|[^:;]*))*):(.*)$/.exec(line);
    if (!m) return [];
    const params: Record<string, string> = {};
    for (const p of (m[2] ?? "").split(";").filter(Boolean)) {
      const [k, ...v] = p.split("=");
      params[(k ?? "").toUpperCase()] = v.join("=").replace(/^"|"$/g, "");
    }
    return [{ name: (m[1] ?? "").toUpperCase(), params, value: m[3] ?? "" }];
  });
}

const icsText = (v: string) =>
  v
    .replace(/\\n/gi, " ")
    .replace(/\\([,;\\])/g, "$1")
    .trim();

/** Offset of a time zone at an instant, in minutes, read through Intl. */
function offset(ms: number, zone: string): number {
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: zone,
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }).formatToParts(ms);
    const g = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
    return (Date.UTC(g("year"), g("month") - 1, g("day"), g("hour"), g("minute"), g("second")) - ms) / 60000;
  } catch {
    return 0;
  }
}

function knownZone(z: string): boolean {
  try {
    new Intl.DateTimeFormat("en", { timeZone: z });
    return true;
  } catch {
    return false;
  }
}

interface Moment {
  day: Day;
  /** Minutes since that local midnight; null for an all-day date. */
  min: number | null;
  /** The instant, when one is known. */
  ms?: number;
}

function moment(p: Prop | undefined, zone: string | undefined): Moment | null {
  if (!p) return null;
  const m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$/.exec(p.value.trim());
  if (!m) return null;
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  if (m[4] === undefined) return { day: `${m[1]}-${m[2]}-${m[3]}`, min: null };
  const wall = Date.UTC(y, mo - 1, d, Number(m[4]), Number(m[5]), Number(m[6] ?? 0));
  const tzid = p.params.TZID;
  let ms: number | undefined;
  if (m[7]) ms = wall;
  // A zone name Intl doesn't know (Outlook writes "India Standard Time") is read as written, never as UTC.
  else if (tzid && zone && tzid !== zone && knownZone(tzid)) {
    // Wall time in its own zone to an instant: subtract that zone's offset, then check once for DST edges.
    const guess = wall - offset(wall, tzid) * 60000;
    ms = wall - offset(guess, tzid) * 60000;
  }
  if (ms === undefined || !zone) {
    const t = ms ?? wall;
    const day = new Date(t).toISOString().slice(0, 10);
    const date = new Date(t);
    return { day, min: date.getUTCHours() * 60 + date.getUTCMinutes(), ...(ms !== undefined ? { ms } : {}) };
  }
  const day = localDay(ms, zone);
  const local = ms + offset(ms, zone) * 60000;
  const ld = new Date(local);
  return { day, min: ld.getUTCHours() * 60 + ld.getUTCMinutes(), ms };
}

function duration(v: string): number {
  const m = /^P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/.exec(v.trim());
  if (!m) return 0;
  return (((Number(m[1] ?? 0) * 7 + Number(m[2] ?? 0)) * 24 + Number(m[3] ?? 0)) * 60 + Number(m[4] ?? 0)) * 60000;
}

export interface IcsOptions {
  /** The person's time zone. Without it, times are taken as written. */
  timeZone?: string;
  /** The days looked at. Repeats the rules can't hold (every other week, yearly) are written out inside them. */
  from?: Day;
  to?: Day;
  /** The words a screen shows for where these came from. */
  source?: string;
  on?: Day;
}

/** A calendar file to event facts. Cancelled events and cancelled occurrences are left out. */
export function readIcs(text: string, opts: IcsOptions = {}): Fact[] {
  const zone = opts.timeZone;
  const source = opts.source ?? "Calendar file";
  const lines = text
    .replace(/\r\n?/g, "\n")
    .replace(/\n[ \t]/g, "")
    .split("\n");
  const blocks: Prop[][] = [];
  let cur: string[] | null = null;
  let depth = 0;
  for (const line of lines) {
    if (/^BEGIN:VEVENT$/i.test(line.trim())) {
      cur = [];
      depth = 0;
    } else if (cur && /^BEGIN:/i.test(line)) depth++;
    else if (cur && /^END:VEVENT$/i.test(line.trim())) {
      blocks.push(props(cur));
      cur = null;
    } else if (cur && /^END:/i.test(line)) depth--;
    else if (cur && depth === 0) cur.push(line);
  }
  const get = (b: Prop[], n: string) => b.find((p) => p.name === n);
  // Overrides of single occurrences, by series and the day they replace.
  const overrides = new Map<string, Day[]>();
  for (const b of blocks) {
    const rid = moment(get(b, "RECURRENCE-ID"), zone);
    const uid = get(b, "UID")?.value ?? "";
    if (rid) overrides.set(uid, [...(overrides.get(uid) ?? []), rid.day]);
  }
  const out: Fact[] = [];
  const on = opts.on ?? opts.from ?? "1970-01-01";
  blocks.forEach((b, n) => {
    if (/cancel/i.test(get(b, "STATUS")?.value ?? "")) return;
    const start = moment(get(b, "DTSTART"), zone);
    if (!start) return;
    const uid = get(b, "UID")?.value ?? `ics-${n}`;
    const rid = get(b, "RECURRENCE-ID");
    const title = icsText(get(b, "SUMMARY")?.value ?? "") || "Busy";
    const endProp = get(b, "DTEND");
    const durProp = get(b, "DURATION");
    let end = moment(endProp, zone);
    if (!end && durProp && start.ms !== undefined) {
      const ms = start.ms + duration(durProp.value);
      end = { day: zone ? localDay(ms, zone) : new Date(ms).toISOString().slice(0, 10), min: null, ms };
    }
    const transparent = /transparent/i.test(get(b, "TRANSP")?.value ?? "");
    let to: Day = start.day;
    let hours: number | null = null;
    if (start.min === null) {
      // All-day: DTEND is the day after.
      to = end ? iso(Math.max(num(start.day), num(end.day) - 1)) : start.day;
    } else {
      const lengthMin =
        start.ms !== undefined && end?.ms !== undefined
          ? (end.ms - start.ms) / 60000
          : end && end.min !== null
            ? (num(end.day) - num(start.day)) * 1440 + end.min - start.min
            : durProp
              ? duration(durProp.value) / 60000
              : 60;
      const endDay = end
        ? end.min === 0 && num(end.day) > num(start.day)
          ? iso(num(end.day) - 1)
          : end.day
        : start.day;
      if (endDay !== start.day) to = endDay;
      else hours = transparent ? 0 : quarter(lengthMin / 60);
    }
    if (transparent && hours === null) hours = 0;
    const ref = rid ? `${uid}@${rid.value}` : uid;
    const base: Event = { kind: "event", ref, on, source, title, from: start.day, to, hours };
    const rrule = get(b, "RRULE")?.value;
    if (!rrule || rid) {
      out.push(base);
      return;
    }
    const skip = [
      ...b
        .filter((p) => p.name === "EXDATE")
        .flatMap((p) => p.value.split(",").map((v) => moment({ ...p, value: v }, zone)?.day)),
      ...(overrides.get(uid) ?? []),
    ].filter((d): d is Day => Boolean(d));
    out.push(...repeat(base, rrule, skip, opts));
  });
  return out;
}

function repeat(e: Event, rrule: string, skip: Day[], opts: IcsOptions): Event[] {
  const r: Record<string, string> = {};
  for (const kv of rrule.split(";")) {
    const [k, v] = kv.split("=");
    if (k && v) r[k.toUpperCase()] = v.toUpperCase();
  }
  const interval = Number(r.INTERVAL ?? 1);
  const untilDay = r.UNTIL ? `${r.UNTIL.slice(0, 4)}-${r.UNTIL.slice(4, 6)}-${r.UNTIL.slice(6, 8)}` : undefined;
  const byday = (r.BYDAY ?? "").split(",").filter(Boolean);
  const plainDays = byday.every((d) => /^[A-Z]{2}$/.test(d));
  const count = r.COUNT ? Number(r.COUNT) : undefined;
  const single = e.from === e.to;

  const weekly = (wd: Set<number>): Event => {
    let until = untilDay;
    if (count) {
      let n = 0;
      for (let d = num(e.from); n < count; d++)
        if (wd.has(weekday(iso(d)))) {
          n++;
          if (n === count) until = iso(d);
        }
    }
    const sk = skip.filter((d) => d >= e.from);
    return {
      ...e,
      repeats: {
        days: daysString(wd),
        ...(until ? { until } : {}),
        ...(sk.length ? { skip: [...new Set(sk)].sort() } : {}),
      },
    };
  };
  if (
    single &&
    interval === 1 &&
    plainDays &&
    (r.FREQ === "WEEKLY" || r.FREQ === "DAILY") &&
    !r.BYMONTHDAY &&
    !r.BYSETPOS
  ) {
    const wd = new Set(
      byday.length ? byday.map((d) => WD.indexOf(d)) : r.FREQ === "DAILY" ? [0, 1, 2, 3, 4, 5, 6] : [weekday(e.from)],
    );
    return [weekly(wd)];
  }
  if (single && interval === 1 && r.FREQ === "MONTHLY" && !r.BYDAY && !r.BYSETPOS) {
    const md = Number(r.BYMONTHDAY ?? e.from.slice(8, 10));
    if (md === -1 || (md >= 1 && md <= 31 && !r.BYMONTHDAY?.includes(","))) {
      let until = untilDay;
      if (count) {
        const y = Number(e.from.slice(0, 4));
        const m = Number(e.from.slice(5, 7)) - 1 + count - 1;
        const first = Date.UTC(y, m, 1) / 864e5;
        const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
        until = iso(first + Math.min(md === -1 ? 31 : md, last) - 1);
      }
      const sk = skip.filter((d) => d >= e.from);
      return [
        {
          ...e,
          repeats: {
            at: md === -1 ? 31 : md,
            ...(until ? { until } : {}),
            ...(sk.length ? { skip: [...new Set(sk)].sort() } : {}),
          },
        },
      ];
    }
  }
  // Anything else is written out one by one inside the days looked at.
  if (!opts.from || !opts.to) return [{ ...e, ref: `${e.ref}@${e.from}` }];
  const days = expand(e.from, r, interval, count, untilDay, opts.to).filter(
    (d) => d >= (opts.from as Day) && !skip.includes(d),
  );
  const len = num(e.to) - num(e.from);
  return days.map((d) => ({ ...e, ref: `${e.ref}@${d}`, from: d, to: iso(num(d) + len) }));
}

function expand(
  start: Day,
  r: Record<string, string>,
  interval: number,
  count: number | undefined,
  until: Day | undefined,
  to: Day,
): Day[] {
  const out: Day[] = [];
  const end = until && until < to ? until : to;
  const s = num(start);
  const y0 = Number(start.slice(0, 4));
  const m0 = Number(start.slice(5, 7)) - 1;
  const d0 = Number(start.slice(8, 10));
  const byday = (r.BYDAY ?? "").split(",").filter(Boolean);
  for (let k = 0; k < 2000 && out.length < (count ?? 2000); k++) {
    let cands: number[] = [];
    if (r.FREQ === "DAILY") cands = [s + k * interval];
    else if (r.FREQ === "WEEKLY") {
      const mon = s - weekday(start) + k * 7 * interval;
      const wds = byday.length ? byday.map((d) => WD.indexOf(d.slice(-2))) : [weekday(start)];
      cands = wds.map((w) => mon + w).sort((a, b) => a - b);
    } else if (r.FREQ === "MONTHLY") {
      const first = Date.UTC(y0, m0 + k * interval, 1) / 864e5;
      const last = new Date(Date.UTC(y0, m0 + k * interval + 1, 0)).getUTCDate();
      if (byday.length) {
        for (const b of byday) {
          const m = /^([+-]?\d)?([A-Z]{2})$/.exec(b);
          if (!m) continue;
          const w = WD.indexOf(m[2] ?? "");
          const nth = Number(m[1] ?? r.BYSETPOS ?? 1);
          const all: number[] = [];
          for (let d = first; d < first + last; d++) if (weekday(iso(d)) === w) all.push(d);
          const pick = nth > 0 ? all[nth - 1] : all[all.length + nth];
          if (pick !== undefined) cands.push(pick);
        }
      } else if (d0 <= last) cands = [first + d0 - 1];
    } else if (r.FREQ === "YEARLY") {
      const t = Date.UTC(y0 + k * interval, m0, d0);
      if (new Date(t).getUTCDate() === d0) cands = [t / 864e5];
    } else return [start];
    for (const c of cands) {
      if (c < s) continue;
      if (c > num(end)) return out;
      out.push(iso(c));
      if (count && out.length >= count) return out;
    }
  }
  return out;
}
