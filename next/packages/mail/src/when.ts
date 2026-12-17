// Dates as Indian mail writes them. Day first: 05/01/2027 is the fifth of January.

import type { Day } from "days";
import { iso, num } from "days";

export interface Found {
  day: Day;
  start: number;
  end: number;
  /** The year was written, not guessed. */
  year: boolean;
}

const MON = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec";
const MONTH = `(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)`;
const monthNo = (s: string): number => MON.split("|").findIndex((m) => s.toLowerCase().startsWith(m.slice(0, 3))) + 1;

function make(y: number, m: number, d: number): Day | null {
  if (m < 1 || m > 12 || d < 1 || d > 31) return null;
  const t = Date.UTC(y, m - 1, d);
  const back = new Date(t);
  if (back.getUTCMonth() !== m - 1 || back.getUTCDate() !== d) return null;
  return back.toISOString().slice(0, 10);
}

const fullYear = (y: string) => (y.length === 2 ? 2000 + Number(y) : Number(y));

/** A day without a year takes the year that puts it nearest to `near`, leaning the way the caller says. */
function guessYear(m: number, d: number, near: Day, lean: "past" | "future" | "any"): Day | null {
  const y = Number(near.slice(0, 4));
  const options = [y - 1, y, y + 1].map((k) => make(k, m, d)).filter((x): x is Day => x !== null);
  const n = num(near);
  const ok = options.filter((o) => (lean === "past" ? num(o) <= n + 1 : lean === "future" ? num(o) >= n - 1 : true));
  ok.sort((a, b) => Math.abs(num(a) - n) - Math.abs(num(b) - n));
  return ok[0] ?? null;
}

const PATTERNS: { re: RegExp; read: (m: RegExpExecArray) => [number | null, number, number] }[] = [
  // 2027-01-15, 2027/01/15
  {
    re: /(?<![\d/.-])(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?![\d/.-]\d)/g,
    read: (m) => [Number(m[1]), Number(m[2]), Number(m[3])],
  },
  // 15-01-2027, 15/01/27, 15.01.2027
  {
    re: /(?<![\d/.:-])(\d{1,2})([-/.])(\d{1,2})\2(\d{4}|\d{2})(?![\d/.:-]?\d)/g,
    read: (m) => [fullYear(m[4] ?? ""), Number(m[3]), Number(m[1])],
  },
  // 15 Jan 2027, 15-Jan-27, 15th January, 2027, 03-DEC-26, 15 Jan '27, 15 Jan
  {
    re: new RegExp(
      String.raw`(?<![\d])(\d{1,2})(?:st|nd|rd|th)?[\s\-/.]*(${MONTH})\.?(?:[\s\-/.,']*(\d{4}|\d{2}(?![\d:])))?(?![a-z])`,
      "gi",
    ),
    read: (m) => [m[3] ? fullYear(m[3]) : null, monthNo(m[2] ?? ""), Number(m[1])],
  },
  // Jan 15, 2027; January 15 2027; Jan 15
  {
    re: new RegExp(String.raw`(?<![a-z])(${MONTH})\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?(?![\d:])`, "gi"),
    read: (m) => [m[3] ? Number(m[3]) : null, monthNo(m[1] ?? ""), Number(m[2])],
  },
];

/** Every date written in the text, in order. Days without a year lean towards `lean` of `near`. */
export function dates(text: string, near: Day, lean: "past" | "future" | "any" = "any"): Found[] {
  const out: Found[] = [];
  for (const p of PATTERNS) {
    for (const m of text.matchAll(p.re)) {
      const start = m.index ?? 0;
      const end = start + m[0].length;
      if (out.some((f) => start < f.end && end > f.start)) continue;
      const [y, mo, d] = p.read(m as RegExpExecArray);
      const day = y === null ? guessYear(mo, d, near, lean) : make(y, mo, d);
      if (day) out.push({ day, start, end, year: y !== null });
    }
  }
  return out.sort((a, b) => a.start - b.start);
}

/** One date string, or null. */
export function date(text: string, near: Day, lean: "past" | "future" | "any" = "any"): Day | null {
  const iso8601 = /^(\d{4})-(\d{2})-(\d{2})/.exec(text.trim());
  if (iso8601) return make(Number(iso8601[1]), Number(iso8601[2]), Number(iso8601[3]));
  return dates(text, near, lean)[0]?.day ?? null;
}

export const within = (d: Day, from: Day, to: Day) => num(d) >= num(from) && num(d) <= num(to);
export const addDays = (d: Day, n: number): Day => iso(num(d) + n);
