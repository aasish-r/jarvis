// The careful reader that runs on the device, with no network. It reads what people really type and says
// nothing (null) when it is not sure: a wrong date is worse than asking.
import { type Day, type Item, iso, monday, num, type Rule, weekday } from "days";
import { type Amount, detect, findAmounts, known, vagueAmounts } from "masking";
import type { Proposed, ReadContext, Reading } from "./types.ts";

// ---- facts: the parts of a sentence that carry a date, a rhythm, a length or a figure ------------------------

type FactBody =
  | { kind: "date"; days: Day[]; to?: Day; wd?: number }
  | { kind: "from"; day: Day }
  | { kind: "until"; day: Day }
  | { kind: "vague"; whole?: boolean }
  | { kind: "weekly"; days: string }
  | { kind: "times"; n: number }
  | { kind: "monthly" }
  | { kind: "dom"; at: number }
  | { kind: "length"; days: number }
  | { kind: "weeks"; n: number }
  | { kind: "hours"; hours: number; time?: string }
  | { kind: "time"; time: string }
  | { kind: "amount"; amount: Amount }
  | { kind: "perweek" }
  | { kind: "link"; words: string; strict: boolean }
  /** "weekend trip": takes whole days, on a weekend not yet chosen. Says nothing about when. */
  | { kind: "whole" };
type Fact = FactBody & { start: number; end: number };

// Thrown from deep inside the reader to give up on the whole sentence.
const DECLINE = Symbol("decline");
const decline = (): never => {
  throw DECLINE;
};

const WORD_NUM: Record<string, number> = {
  a: 1,
  an: 1,
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  five: 5,
  six: 6,
  seven: 7,
  eight: 8,
  nine: 9,
  ten: 10,
  once: 1,
  twice: 2,
  thrice: 3,
};
const count = (w: string): number => WORD_NUM[w] ?? Number(w);

const MONTH = String.raw`(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?`;
const DAY = String.raw`(\d{1,2})(?:st|nd|rd|th)?`;
const YEAR = String.raw`(?:,?\s+(20\d\d))?`;
const TO = String.raw`\s*(?:-|–|to|till|until|through|thru)\s*`;
const PART = String.raw`(?:\s+(?:morning|evening|night|afternoon)s?)?`;
const WEEKDAY_FULL = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
const WD = "(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?|mon|tues?|wed|thur?s?|fri|sat|sun";

const monthIndex = (m: string): number =>
  ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"].indexOf(m.slice(0, 3));
const weekdayIndex = (w: string): number => WEEKDAY_FULL.findIndex((d) => d.startsWith(w.slice(0, 3)));

// ---- dates ------------------------------------------------------------------------------------------------------

function makeDay(y: number, m: number, d: number): Day | null {
  const t = Date.UTC(y, m, d);
  const dt = new Date(t);
  if (dt.getUTCMonth() !== m || dt.getUTCDate() !== d) return null;
  return dt.toISOString().slice(0, 10);
}

/** A day and month with no year: the next one, unless it was within the last two months (then: not sure). */
function dayFor(today: Day, d: number, m: number, y?: number): Day {
  if (m < 0 || m > 11) return decline();
  const thisYear = Number(today.slice(0, 4));
  if (y) {
    const day = makeDay(y, m, d) ?? decline();
    if (day < today) decline();
    return day;
  }
  const here = makeDay(thisYear, m, d);
  if (here && here >= today) return here;
  if (here && num(today) - num(here) <= 62) decline();
  return makeDay(thisYear + 1, m, d) ?? decline();
}

function range(today: Day, from: Day, d2: number, m2: number, y2?: number): { from: Day; to: Day } {
  let to = y2 ? makeDay(y2, m2, d2) : makeDay(Number(from.slice(0, 4)), m2, d2);
  if (to && to < from && !y2) to = makeDay(Number(from.slice(0, 4)) + 1, m2, d2);
  if (!to || to < from || num(to) - num(from) > 62 || from < today) return decline();
  return { from, to };
}

function nextWeekday(today: Day, w: number, mode: "" | "this" | "next" | "coming"): Day {
  const t = num(today);
  const mon = monday(t);
  if (mode === "this") {
    const d = mon + w;
    if (d < t) decline();
    return iso(d);
  }
  if (mode === "next") return iso(mon + 7 + w);
  let d = t + 1;
  while (weekday(d) !== w) d++;
  return iso(d);
}

function weekend(today: Day, next: boolean): { from: Day; to: Day } {
  const t = num(today);
  const sat = monday(t) + 5 + (next ? 7 : 0);
  return { from: iso(Math.max(sat, t)), to: iso(sat + 1) };
}

const consecutive = (days: Day[]) => days.every((d, i) => i === 0 || num(d) === num(days[i - 1] ?? d) + 1);

// ---- the sentence -----------------------------------------------------------------------------------------------

interface Scan {
  s: string;
  facts: Fact[];
  taken: boolean[];
}

function claim(sc: Scan, re: RegExp, make: (m: RegExpMatchArray) => FactBody | null): void {
  for (const m of sc.s.matchAll(re)) {
    const start = m.index ?? 0;
    const end = start + m[0].length;
    if (sc.taken.slice(start, end).some(Boolean)) continue;
    const body = make(m);
    if (!body) continue;
    sc.facts.push({ ...body, start, end } as Fact);
    for (let i = start; i < end; i++) sc.taken[i] = true;
  }
}

/** A date with a word before it: "from 16 jan" starts a rhythm, "till 13 feb" ends one, "by 5 jan" is vague. */
function withPrefix(pre: string | undefined, days: Day[], to?: Day): FactBody {
  const p = (pre ?? "").trim();
  const first = days[0] ?? decline();
  if (/^(from|starting|starting on|starting from|beginning|begins|starts|from the)$/.test(p) && !to)
    return { kind: "from", day: first };
  if (/^(till|until|up to|through|thru|to)$/.test(p) && !to) return { kind: "until", day: first };
  if (/^(by|before|after|around|since)$/.test(p)) return { kind: "vague" };
  return to ? { kind: "date", days, to } : { kind: "date", days };
}
const PRE = String.raw`(?:\b(on|from|starting(?: on| from)?|beginning|begins|starts|till|until|up to|through|thru|by|before|after|around|since)\s+)?(?:the\s+)?`;

function scanFacts(text: string, today: Day): Scan {
  const s = text.toLowerCase().replace(/[’‘]/g, "'");
  const sc: Scan = { s, facts: [], taken: Array.from({ length: s.length }, () => false) };

  // Not representable: every other week, fortnightly. Better to ask than to guess.
  if (/\b(every other|alternate|biweekly|fortnight(ly)?|every (two|2) weeks|every few)\b/.test(s)) decline();

  // Times a week: "3x a week", "twice a week", "gym 4 times weekly".
  claim(
    sc,
    /\b(?:(once|twice|thrice)|(\d|one|two|three|four|five|six|seven)\s*(?:x|times))\s*(?:(?:a|per|each|every|in a)\s*week|\/\s*week|weekly)\b/g,
    (m) => {
      const n = count(m[1] ?? m[2] ?? "");
      return n >= 1 && n <= 7 ? { kind: "times", n } : decline();
    },
  );

  // Rhythms on named days.
  claim(sc, /\b(?:every|each)\s+(day|weekday|weekend|morning|evening|night)\b|\bdaily\b/g, (m) => ({
    kind: "weekly",
    days: m[1] === "weekday" ? "MTWTF--" : m[1] === "weekend" ? "-----SS" : "MTWTFSS",
  }));
  // "some weekends", "a few evenings": now and then, on days not known. Never every one of them.
  claim(
    sc,
    /\b(?:some|a\s+few|few|most|many|several|occasional|the\s+odd)\s+(weekends|saturdays|sundays|days|evenings|nights|mornings|weeks)\b/g,
    (m) => ({ kind: "vague", whole: /^(weekends|saturdays|sundays|days)$/.test(m[1] ?? "") }),
  );
  claim(sc, /\b(?:on\s+)?(weekdays|weekends)\b/g, (m) => ({
    kind: "weekly",
    days: m[1] === "weekdays" ? "MTWTF--" : "-----SS",
  }));

  // Ranges and dates with a month.
  const mkd = (d: string | undefined, m: string | undefined, y: string | undefined) =>
    dayFor(today, Number(d), monthIndex(m ?? ""), y ? Number(y) : undefined);
  claim(sc, new RegExp(String.raw`${PRE}(20\d\d)-(\d\d)-(\d\d)\b`, "g"), (m) => {
    const day = makeDay(Number(m[2]), Number(m[3]) - 1, Number(m[4])) ?? decline();
    if (day < today) decline();
    return withPrefix(m[1], [day]);
  });
  claim(
    sc,
    new RegExp(String.raw`${PRE}\b${DAY}\s+(?:of\s+)?${MONTH}${YEAR}${TO}${DAY}\s+(?:of\s+)?${MONTH}${YEAR}\b`, "g"),
    (m) => {
      const from = mkd(m[2], m[3], m[4]);
      const r = range(today, from, Number(m[5]), monthIndex(m[6] ?? ""), m[7] ? Number(m[7]) : undefined);
      return withPrefix(m[1], [r.from], r.to);
    },
  );
  claim(sc, new RegExp(String.raw`${PRE}\b${MONTH}\s+${DAY}${YEAR}${TO}${MONTH}\s+${DAY}${YEAR}\b`, "g"), (m) => {
    const from = mkd(m[3], m[2], m[4]);
    const r = range(today, from, Number(m[6]), monthIndex(m[5] ?? ""), m[7] ? Number(m[7]) : undefined);
    return withPrefix(m[1], [r.from], r.to);
  });
  const sameMonth = (pre: string | undefined, d1: string, link: string, d2: string, mon: string, y?: string) => {
    const from = mkd(d1, mon, y);
    if (/and|&|,/.test(link)) {
      const second = mkd(d2, mon, y);
      if (second <= from) decline();
      const days = [from, second];
      return consecutive(days) ? withPrefix(pre, [from], second) : withPrefix(pre, days);
    }
    const r = range(today, from, Number(d2), monthIndex(mon), y ? Number(y) : undefined);
    return withPrefix(pre, [r.from], r.to);
  };
  claim(
    sc,
    new RegExp(
      String.raw`${PRE}\b${DAY}(\s*(?:-|–|to|till|through|and|&|,)\s*)${DAY}\s+(?:of\s+)?${MONTH}${YEAR}\b`,
      "g",
    ),
    (m) => sameMonth(m[1], m[2] ?? "", m[3] ?? "", m[4] ?? "", m[5] ?? "", m[6]),
  );
  claim(
    sc,
    new RegExp(String.raw`${PRE}\b${MONTH}\s+${DAY}(\s*(?:-|–|to|and|&)\s*)${DAY}${YEAR}\b(?!\s*(?:am|pm|:))`, "g"),
    (m) => sameMonth(m[1], m[3] ?? "", m[4] ?? "", m[5] ?? "", m[2] ?? "", m[6]),
  );
  claim(sc, new RegExp(String.raw`${PRE}\b${DAY}\s+(?:of\s+)?${MONTH}${YEAR}${PART}\b`, "g"), (m) =>
    withPrefix(m[1], [mkd(m[2], m[3], m[4])]),
  );
  // "jan 15", but "may 5" only when it cannot be the verb ("I may 5k"): it needs a day that is not money.
  claim(
    sc,
    new RegExp(String.raw`${PRE}\b${MONTH}\s+${DAY}${YEAR}${PART}\b(?!\s*(?:k|am|pm|:|\.\d|,\d|\d))`, "g"),
    (m) => withPrefix(m[1], [mkd(m[3], m[2], m[4])]),
  );
  // 12/01 and 12/01/2027: day first.
  claim(sc, new RegExp(String.raw`${PRE}(?<![\d/])(\d{1,2})\/(\d{1,2})(?:\/((?:20)?\d\d))?(?![\d/])`, "g"), (m) => {
    const y = m[4] ? Number(m[4].length === 2 ? `20${m[4]}` : m[4]) : undefined;
    return withPrefix(m[1], [dayFor(today, Number(m[2]), Number(m[3]) - 1, y)]);
  });

  // Day of the month: "on the 1st", "last day of the month", "month end".
  claim(
    sc,
    /\b(?:on\s+)?(?:the\s+)?(?:last\s+day|end)\s+of\s+(?:the\s+|every\s+|each\s+)?month\b|\b(?:on\s+)?(?:the\s+)?month[- ]end\b/g,
    () => ({ kind: "dom", at: 31 }),
  );
  claim(
    sc,
    new RegExp(
      String.raw`\b(?:on\s+)?(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)(?:\s+of\s+(?:every|each|the)\s+month|\s+every\s+month)?\b(?!\s+(?:of\s+)?${MONTH})`,
      "g",
    ),
    (m) => {
      const at = Number(m[1]);
      return at >= 1 && at <= 31 ? { kind: "dom", at } : decline();
    },
  );
  claim(sc, /\b(?:every|each|a|per)\s+month\b|\/\s*month\b|\bmonthly\b/g, () => ({ kind: "monthly" }));
  if (/\blast\s+working\s+day\b/.test(s)) decline();

  // Weekdays: a rhythm with "every" or a plural, one day otherwise.
  claim(
    sc,
    new RegExp(
      String.raw`\b(?:(every|each|weekly on|on|this|next|coming|from|starting(?: on| from)?|till|until|by)\s+)?\b(${WD})((?:(?:\s*(?:,\s*(?:and\b|&)?|\band\b|&|\/|\bor\b)\s*|\s+)(?:${WD}))*)\b${PART}`,
      "g",
    ),
    (m) => {
      const pre = m[1] ?? "";
      const names = [m[2] ?? "", ...(m[3] ?? "").split(/\s*(?:,|\band\b|&|\/|\bor\b)\s*|\s+/).filter(Boolean)];
      // Short forms that are also words ("sat", "sun", "wed") need a word before them.
      const rest = s.slice((m.index ?? 0) + m[0].length);
      const timeAfter = /^\s+(?:at\s+)?\d{1,2}(?:[:.]\d\d)?\s*(?:am|pm)\b/.test(rest);
      // ...or to end the sentence: "haircut sat".
      const last = /^\s*[.!]?\s*$/.test(rest) && (m.index ?? 0) > 0;
      if (!pre && !timeAfter && !last && names.length === 1 && /^(sat|sun|wed|mon)$/.test(names[0] ?? "")) return null;
      if (/\bor\b/.test(m[3] ?? "")) decline();
      // "tuesdays", or "tue and thu evenings": a rhythm.
      const plural = names.some((n) => /(day)s$/.test(n)) || /(?:morning|evening|night|afternoon)s$/.test(m[0]);
      const idx = names.map(weekdayIndex);
      if (idx.some((i) => i < 0)) decline();
      // "gym mon wed fri", "gym mon, wed and fri": a list like that is a rhythm. "mon and wed" could be two days.
      const list = /^(on)?$/.test(pre) && (names.length > 2 || (names.length === 2 && /^\s+[a-z]+$/.test(m[3] ?? "")));
      if (/^(every|each|weekly on)$/.test(pre) || plural || list) {
        const days = Array.from("MTWTFSS", (c, i) => (idx.includes(i) ? c : "-")).join("");
        return { kind: "weekly", days };
      }
      if (names.length > 1) decline();
      const w = idx[0] ?? decline();
      const mode = /^(this|next|coming)$/.test(pre) ? (pre as "this" | "next" | "coming") : "";
      const body = withPrefix(pre, [nextWeekday(today, w, mode)]);
      return body.kind === "date" && !mode ? { ...body, wd: w } : body;
    },
  );

  claim(
    sc,
    /\b(?:(on|from|starting|till|until|by)\s+)?(today|tonight|tomorrow|day after tomorrow)(?:\s+(?:morning|evening|night|afternoon))?\b/g,
    (m) => {
      const t = num(today);
      const d = m[2] === "tomorrow" ? t + 1 : m[2] === "day after tomorrow" ? t + 2 : t;
      return withPrefix(m[1], [iso(d)]);
    },
  );
  // "a weekend in Pondicherry": whole days, on a weekend not yet chosen.
  claim(sc, /\b(?:a|one|some)\s+(?:long\s+)?weekend\b/g, () => ({ kind: "vague", whole: true }));
  // "weekend trip", "weekend getaway": a kind of trip, not this weekend.
  claim(
    sc,
    /(?<!\b(?:on|from|till|until|by|this|next|coming|the|that)\s+)\bweekend(?=\s+[a-z])(?!\s+(?:of|in|on|at|and|&)\b)/g,
    () => ({
      kind: "whole",
    }),
  );
  claim(sc, /\b(?:(on|from|till|until|by)\s+)?(?:(this|next|coming|the)\s+)?weekend\b/g, (m) => {
    const w = weekend(today, m[2] === "next");
    return withPrefix(m[1], [w.from], w.to);
  });
  claim(sc, /\b(?:from|starting)\s+next\s+week\b/g, () => ({ kind: "from", day: iso(monday(num(today)) + 7) }));
  claim(sc, /\b(?:from|starting)\s+next\s+month\b/g, () => {
    const [y, m] = today.split("-").map(Number);
    return { kind: "from", day: makeDay(m === 12 ? (y ?? 0) + 1 : (y ?? 0), (m ?? 1) % 12, 1) ?? decline() };
  });

  // Vague: a month, a season, "soon".
  claim(
    sc,
    new RegExp(
      String.raw`\b(?:(?:mid|early|late|end of|start of|beginning of|middle of|in|by|before|around|during|sometime in|some time in|after)[\s-]*(?:the\s+)?(?:month\s+of\s+)?${MONTH}(?:\s+20\d\d)?|${MONTH}\s+end|mid[\s-]*${MONTH})\b`,
      "g",
    ),
    () => ({ kind: "vague" }),
  );
  claim(
    sc,
    /\b(sometime soon|some time soon|soon|sometime|some time|someday|some day|one day|later|eventually|at some point|this month|next month|this week|next week|this year|next year|(?:this|next) (?:summer|winter|spring|autumn|monsoon)|in (?:a few|a couple of|\d+|two|three|four|a) (?:days?|weeks?|months?))\b/g,
    () => ({ kind: "vague" }),
  );
  // A month alone ("jan trip"), but not "may" or "march", which are also words.
  claim(
    sc,
    /\b(jan(?:uary)?|feb(?:ruary)?|apr(?:il)?|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b/g,
    () => ({
      kind: "vague",
    }),
  );

  // Lengths: "for 3 days", "4 nights", "for 6 weeks".
  claim(sc, /\b(?:for\s+(a|one)|(?:for\s+)?(\d+|two|three|four|five|six|seven|ten))\s+(days?|nights?)\b/g, (m) => {
    const n = count(m[1] ?? m[2] ?? "");
    return { kind: "length", days: m[3]?.startsWith("night") ? n + 1 : n };
  });
  claim(sc, /\bfor\s+(?:the\s+next\s+)?(\d+|a|one|two|three|four|five|six|seven|eight|ten)\s+weeks?\b/g, (m) => ({
    kind: "weeks",
    n: count(m[1] ?? ""),
  }));

  // Hours: "5 hours", "an hour", "90 mins", "4-6pm".
  claim(
    sc,
    /\b(?:from\s+)?(\d{1,2})(?:[:.](\d\d))?\s*(am|pm)?\s*(?:-|–|to|till|until)\s*(\d{1,2})(?:[:.](\d\d))?\s*(am|pm)\b/g,
    (m) => {
      const ap2 = m[6] ?? "";
      const ap1 = m[3] ?? ap2;
      const h = (hh: string | undefined, mm: string | undefined, ap: string) =>
        ((Number(hh) % 12) + (ap === "pm" ? 12 : 0)) * 60 + Number(mm ?? 0);
      const a = h(m[1], m[2], ap1);
      const b = h(m[4], m[5], ap2);
      if (b <= a) decline();
      return { kind: "hours", hours: (b - a) / 60, time: m[0].replace(/^from\s+/, "").trim() };
    },
  );
  claim(
    sc,
    /\b(?:for\s+)?(an?|one|two|three|four|five|six|seven|eight|\d+(?:\.\d+)?)\s*(?:and\s+a\s+half\s+)?(?:hours?|hrs?|h)\b(?:\s+and\s+a\s+half)?/g,
    (m) => {
      const n = count(m[1] ?? "") + (/half/.test(m[0]) ? 0.5 : 0);
      return n > 0 && n <= 16 ? { kind: "hours", hours: n } : decline();
    },
  );
  claim(sc, /\b(?:for\s+)?half\s+an\s+hour\b/g, () => ({ kind: "hours", hours: 0.5 }));
  claim(sc, /\b(?:for\s+)?(\d{1,3})\s*(?:mins?|minutes?)\b/g, (m) => {
    const n = Number(m[1]);
    return n > 0 && n <= 600 ? { kind: "hours", hours: Math.round((n / 60) * 4) / 4 } : decline();
  });
  claim(
    sc,
    /\b(?:at\s+)?(\d{1,2})(?:[:.](\d\d))?\s*(am|pm)\b|\b(?:at\s+)?(\d{1,2}):(\d\d)\b|\b(?:at\s+)?(noon|midday)\b/g,
    (m) => {
      const hh = Number(m[1] ?? m[4] ?? 12);
      if (hh > 23 || (m[3] && hh > 12)) decline();
      return { kind: "time", time: m[0].replace(/^at\s+/, "").trim() };
    },
  );

  // Money. A figure is used only when the word after it fits money ("10k run" is a distance, not money).
  for (const a of findAmounts(text)) {
    if (sc.taken.slice(a.start, a.end).some(Boolean)) continue;
    const after = s.slice(a.end).match(/^\s*([a-z/]+|[,.;!?]|$)/)?.[1] ?? "";
    if (
      !/^(|[,.;!?]|on|for|a|an|per|every|each|in|into|from|by|due|and|to|till|until|at|this|next|is|was|pm|monthly|weekly|\/month|\/week|with|budget|left|of|approx|or|lands?|comes?|arrives?|credited|due|gets?|goes|is|are)$/.test(
        after,
      )
    )
      decline();
    if (after === "or") decline();
    // "a 10k on 7 feb", "5k run": a distance, not money.
    if (
      !a.currency &&
      /^\d{1,3}\s?k$/i.test(text.slice(a.start, a.end)) &&
      /\b(run|runs|running|race|marathon|km|walk|ride|cycle|cycling|swim|jog)\b/.test(s)
    )
      decline();
    sc.facts.push({ kind: "amount", amount: a, start: a.start, end: a.end });
    for (let i = a.start; i < a.end; i++) sc.taken[i] = true;
  }
  claim(sc, /\b(?:a|per|each|every)\s+week\b|\/\s*week\b|\bweekly\b/g, () => ({ kind: "perweek" }));
  // "22k pm": per month, only straight after a figure.
  for (const f of [...sc.facts]) {
    if (f.kind !== "amount") continue;
    const m = /^\s*(p\.?m\.?)(?![a-z])/.exec(s.slice(f.end));
    if (!m) continue;
    const start = f.end + (m.index ?? 0) + (m[0].length - (m[1] ?? "").length);
    const end = f.end + m[0].length;
    sc.facts.push({ kind: "monthly", start, end });
    for (let i = start; i < end; i++) sc.taken[i] = true;
  }

  // "till the race", "until my exam", "for the shop": resolved against wants later.
  claim(
    sc,
    /\b(till|until|up to|before|leading up to|ahead of|for)\s+(?:the|my|our)\s+([a-z' -]+?)(?=$|[,.;!?]|\s+(?:and|with|from|on|every|each|at|in)\b)/g,
    (m) => ({ kind: "link", words: (m[2] ?? "").trim(), strict: m[1] !== "for" }),
  );
  return sc;
}

// ---- what kind of thing it is ------------------------------------------------------------------------------------

interface Kind {
  re: RegExp;
  hours?: number;
  whole?: boolean;
  flex?: boolean;
  /** What it is, for linking: a "run" serves a "race". */
  group?: string;
  serves?: string;
}
const KINDS: Kind[] = [
  { re: /\blong runs?\b/, hours: 2.5, flex: true, group: "run", serves: "race" },
  { re: /\b(half[- ]marathon|marathon|ultra|triathlon|race|duathlon)\b/, whole: true, group: "race" },
  { re: /\b(runs?|running|jog|jogging|tempo|intervals)\b/, hours: 1, flex: true, group: "run", serves: "race" },
  { re: /\b(party|get-together|housewarming|celebration)\b/, hours: 4 },
  {
    re: /\b(gym|workouts?|work out|yoga|pilates|zumba|aerobics|swim|swimming|cycling|crossfit|strength|exercise|walks?|walking|stretching|badminton|tennis|football|cricket|squash|climbing|training)\b/,
    hours: 1,
    flex: true,
  },
  { re: /\b(practice|practise|rehearsal|riyaz)\b/, hours: 1, flex: true, group: "practice", serves: "perform" },
  { re: /\b(study|studying|revision|revise)\b/, hours: 2, flex: true, group: "study", serves: "exam" },
  { re: /\b(dentist|doctor|physio|therapy|therapist|check-?up|appointment|haircut|salon|vet)\b/, hours: 1 },
  { re: /\b(class|classes|lesson|lessons|tuition|coaching)\b/, hours: 1 },
  { re: /\b(meeting|interview|call)\b/, hours: 1 },
  { re: /\b(dinner|drinks|date night)\b/, hours: 2 },
  { re: /\b(lunch|brunch|breakfast)\b/, hours: 1.5 },
  { re: /\bcoffee\b(?!\s+(?:machine|maker|grinder|table|beans|set))/, hours: 1 },
  { re: /\b(concert|gig|recital|performance)\b/, hours: 3, group: "perform" },
  { re: /\b(movie|film|play|show|match|game)\b/, hours: 3 },
  { re: /\b(exams?|finals)\b/, whole: true, group: "exam" },
  {
    re: /\b(trip|holiday|vacation|getaway|wedding|marriage|sangeet|mehendi|haldi|reception|festival|conference|retreat|camp|camping|trek|trekking|hike|hiking|offsite|visit|visiting|travel|moving|move house|shifting|birthday|anniversary|day off|leave|graduation|funeral|puja|pooja|opens|opening|launch|fair|surgery|operation|shifts?|night shift)\b/,
    whole: true,
  },
];
/** The most days in a row anything but time away may take without saying which days of the week. */
const LONGEST_UNBROKEN = 14;
/** Time away, which may take every day for weeks. */
const AWAY =
  /\b(trip|holiday|vacation|getaway|travel|travelling|traveling|tour|abroad|stay|staying|visit|visiting|leave|sabbatical|honeymoon|retreat|away|off)\b/;
const kindOf = (title: string): Kind | undefined => KINDS.find((k) => k.re.test(title.toLowerCase()));

const OUT =
  /\b(rent|emi|loan|bills?|fees?|deposit|insurance|premium|subscription|sip|tax|payment|instal?ment|maintenance|mortgage)\b/;
const IN =
  /\b(salary|paycheck|payday|pay day|wages|stipend|income|bonus|refund|reimbursement|dividend|freelance|get paid|getting paid)\b/;
const RECURRING = /\b(rent|emi|sip|subscription|salary|wages|stipend|bills?|paycheck|maintenance)\b/;
const BALANCE = /\b(i have|i've got|ive got|we have|balance|in (?:the|my) (?:bank|account)|in my savings|savings of)\b/;
// Words around a payment that are not its name: "salary lands on the 30th", "tickets cost 3k".
const MONEY_VERBS =
  /\b(lands?|comes? in|comes|arrives?|gets? credited|credited|is due|due|goes out|costs?|price|budget|approx|approximately|around|about|roughly|total|tickets?|fare)\b/gi;
const HEDGE =
  /\b(may(?!\s*\d)|maybe|might|perhaps|possibly|thinking (?:of|about)|considering|should i|should we|what if|could i|could we|would like|i'd like|i wish|wish|wanna|hoping|hope to|wondering|tempted|how about|if i)\b/;

const CHANGE =
  /\b(?:goes|go|going|went|gone)\s+(?:up|down)\b|\b(?:increase[sd]?|hike[sd]?|raised?|rises?|drops?|reduced?|cut|changes?|changed|instead|shift(?:ed)? to|reschedul\w*|push(?:ed)? to)\b/;
// Words that mean the reader missed a date, a time or a twist. Left over in a title, they mean: decline.
const TIMEY = new Set(
  `day days week weeks weekly month months monthly year years yearly weekend weekends next last every each till until
  before after since during times twice once thrice daily min mins minute minutes am pm o'clock few couple
  tomorrow today tonight yesterday noon midnight between or not no don't dont didn't cancel cancelled canceled
  postponed postpone moved instead except skip skipping was went paid spent already per lakh lakhs lac rs inr rupees
  dollars bucks k jan january feb february mar march apr april jun june jul july aug august sep sept september oct
  october nov november dec december monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu
  thurs fri sat sun mondays tuesdays wednesdays thursdays fridays saturdays sundays alternate fortnight usually
  sometimes often again later earlier first second third owe owes owed lend lent borrow borrowed cant can't cannot
  won't wont`
    .split(/\s+/)
    .filter(Boolean),
);
const LEAD =
  /^(?:(?:saving up for|saving for|save up for|save for|i|i'm|im|i've|ive|i'll|i'd|we|we're|we've|we'll|am|are|is|will|have|has|got|going|gonna|go|to|maybe|perhaps|possibly|probably|might|could|should|would|like|want|wanna|need|plan|planning|hoping|hope|thinking|of|about|considering|what|if|how|there's|there|a|an|the|my|our|buy|buying|get|getting|do|doing|book|booking|also|and|then|plus|so|just|wondering|tempted|wish|i wish|should|shall|be|in)(?:\s+|$))+/i;
const TRAIL =
  /(?:\s+(?:on|at|in|for|from|by|the|of|with|and|to|till|until|every|each|per|a|an|is|are|was|this|next|starting|around|maybe|please|too|also))+$/i;

function cleanTitle(raw: string): string {
  let t = raw
    .replace(/[?!;:()"]/g, " ")
    .replace(/\s*,[\s,]*/g, ", ")
    .replace(/\s+/g, " ");
  for (let i = 0; i < 4; i++) {
    t = t
      .replace(/^[.,\s-]+|[.,\s-]+$/g, "")
      .replace(LEAD, "")
      .replace(TRAIL, "")
      .trim();
  }
  return t.replace(/^(?:run|running|do|doing)\s+(?:a|the|my)\s+/i, "");
}

const sentenceCase = (t: string) => (t ? (t[0]?.toUpperCase() ?? "") + t.slice(1) : t).replace(/'/g, "’");

// ---- clauses ----------------------------------------------------------------------------------------------------

interface Clause {
  start: number;
  end: number;
  facts: Fact[];
  /** The words left once the facts are taken out, in the person's own casing. */
  residue: string;
}

const SIGNAL = new Set<Fact["kind"]>(["date", "vague", "weekly", "times", "monthly", "dom", "amount", "from"]);
const hasSignal = (facts: Fact[]) => facts.some((f) => SIGNAL.has(f.kind));

function clauseOf(text: string, sc: Scan, start: number, end: number): Clause {
  const facts = sc.facts.filter((f) => f.start >= start && f.end <= end);
  let residue = "";
  for (let i = start; i < end; i++) residue += sc.taken[i] ? " " : (text[i] ?? "");
  return { start, end, facts, residue };
}

function clauses(text: string, sc: Scan): Clause[] {
  const { s, taken } = sc;
  // Hard breaks: , ; . ! ? and new lines, outside facts.
  const hard: [number, number][] = [];
  let from = 0;
  for (let i = 0; i < s.length; i++) {
    const c = s[i] ?? "";
    const isBreak = /[,;!?\n]/.test(c) || (c === "." && (i === s.length - 1 || /\s/.test(s[i + 1] ?? "")));
    if (isBreak && !taken[i]) {
      if (i > from) hard.push([from, i]);
      from = i + 1;
    }
  }
  if (from < s.length) hard.push([from, s.length]);

  // Soft breaks ("and", "with", "plus", "also", "then") split only when both sides carry a date, rhythm or figure.
  const parts: Clause[] = [];
  for (const [a, b] of hard) {
    const cuts: number[] = [a];
    for (const m of s.slice(a, b).matchAll(/\s(?:and|&|with|plus|also|then)\s/g)) {
      const at = a + (m.index ?? 0);
      if (!taken.slice(at, at + m[0].length).some(Boolean)) cuts.push(at);
    }
    cuts.push(b);
    let cur = clauseOf(text, sc, cuts[0] ?? a, cuts[1] ?? b);
    for (let i = 1; i < cuts.length - 1; i++) {
      const next = clauseOf(text, sc, cuts[i] ?? a, cuts[i + 1] ?? b);
      if (hasSignal(cur.facts) && hasSignal(next.facts) && cleanTitle(next.residue)) {
        parts.push(cur);
        cur = next;
      } else cur = clauseOf(text, sc, cur.start, next.end);
    }
    parts.push(cur);
  }

  // A part with no words of its own (", 28k", "15 to 17 January") belongs to the one before it.
  const out: Clause[] = [];
  for (const p of parts) {
    const prev = out[out.length - 1];
    const words = cleanTitle(p.residue);
    // Words that only describe a figure ("tickets 3,000", "due 5th") belong to the clause before.
    const bare = cleanTitle(p.residue.replace(MONEY_VERBS, " ").replace(/\b(the|for|is|are|of|on)\b/gi, " "));
    const costOnly = p.facts.length > 0 && p.facts.every((f) => f.kind === "amount" || f.kind === "dom") && !bare;
    if (prev && (!words || costOnly)) out[out.length - 1] = clauseOf(text, sc, prev.start, p.end);
    else if (prev && !hasSignal(prev.facts) && /^[A-Z][\p{L}'’]*(?:\s+(?:and|&)\s+[A-Z][\p{L}'’]*)*$/u.test(words))
      // "dinner with Meera, Ravi and Sam on friday": a list of names carries on the clause before.
      out[out.length - 1] = clauseOf(text, sc, prev.start, p.end);
    else out.push(p);
  }
  // Words with nothing else, before a part with no words ("goa with ravi" then ", 15-17 jan"), are joined above;
  // a first part with no words at all joins the next.
  if (out.length > 1 && !cleanTitle(out[0]?.residue ?? "")) {
    const [a, b] = out;
    if (a && b) out.splice(0, 2, clauseOf(text, sc, a.start, b.end));
  }
  return out;
}

// ---- items ------------------------------------------------------------------------------------------------------

interface Draft {
  proposed: Proposed;
  link?: { words: string; strict: boolean };
  rhythm: boolean;
  dated: boolean;
  kind?: Kind;
}

const only = <K extends Fact["kind"]>(facts: Fact[], kind: K): Extract<Fact, { kind: K }> | undefined => {
  const all = facts.filter((f) => f.kind === kind) as Extract<Fact, { kind: K }>[];
  if (all.length > 1) decline();
  return all[0];
};

function draft(c: Clause, today: Day, question: boolean, id: () => string): Draft[] {
  const f = c.facts;
  let date = only(f, "date");
  const vague = only(f, "vague");
  let weekly = only(f, "weekly");
  const times = only(f, "times");
  const monthly = only(f, "monthly");
  const dom = only(f, "dom");
  const fromF = only(f, "from");
  const untilF = only(f, "until");
  const length = only(f, "length");
  const weeks = only(f, "weeks");
  const hoursF = only(f, "hours");
  const timeF = only(f, "time");
  const amountF = only(f, "amount");
  const perweek = only(f, "perweek");
  const link = only(f, "link");
  const wholeHint = f.some((x) => x.kind === "whole");
  // "long runs on saturday till the race": a weekday that runs till something is every one of them.
  if (date?.wd !== undefined && link?.strict && !weekly && !date.to && date.days.length === 1) {
    weekly = {
      kind: "weekly",
      days: Array.from("MTWTFSS", (c, i) => (i === date?.wd ? c : "-")).join(""),
      start: date.start,
      end: date.end,
    };
    date = undefined;
  }

  const lower = c.residue.toLowerCase().replace(/[’‘]/g, "'");
  const hedge = question || HEDGE.test(lower);
  let residue = c.residue.replace(new RegExp(HEDGE.source, "gi"), " ");
  const balance = amountF && BALANCE.test(lower) && !IN.test(lower) && !OUT.test(lower);
  if (amountF && perweek)
    residue = residue.replace(/\b(i|we|spend|spending|usually|normally|about|around|roughly)\b/gi, " ");
  if (balance) residue = residue.replace(new RegExp(BALANCE.source, "gi"), " ");
  if (amountF) residue = residue.replace(MONEY_VERBS, " ");
  let title = cleanTitle(residue);

  // Anything time-like left over means the reader missed part of the sentence.
  const words = title
    .toLowerCase()
    .replace(/[’‘]/g, "'")
    .replace(/\bday off\b/g, "off")
    .split(/[\s/–-]+/)
    .filter(Boolean);
  if (words.some((w) => /\d/.test(w) || TIMEY.has(w.replace(/[^a-z']/g, "")))) decline();
  if (link?.strict === false && words.length === 0) decline();
  // A change to something that already exists ("rent goes up to 24k") is not a new item.
  if (CHANGE.test(lower)) decline();

  const rhythmCount = [weekly, times, monthly ?? (dom && RECURRING.test(lower) ? dom : undefined)].filter(
    Boolean,
  ).length;
  if (rhythmCount > 1) decline();
  if ([date, vague].filter(Boolean).length > 1) decline();
  if (weekly && times) decline();

  const amount = amountF?.amount;
  const out = amount && !IN.test(lower) && !balance;
  const income = amount && !balance && IN.test(lower);
  const kind = kindOf(title);
  const basis = { kind: "said" as const, note: "your sentence", on: today };
  const currency = amount?.currency ? { currency: amount.currency } : {};
  const settled = !hedge;

  // Money they have now.
  if (balance) {
    if (date || vague || weekly || times || monthly || dom || Array.isArray(amount?.value)) decline();
    const value = amount?.value as number;
    return [
      {
        proposed: {
          item: {
            id: id(),
            of: null,
            title: "In the bank",
            when: { from: today },
            hours: 0,
            yes: true,
            have: true,
            amount: value,
            basis,
          },
          ...currency,
        },
        rhythm: false,
        dated: false,
      },
    ];
  }

  // Everyday spending: "I spend 3-5k a week", "groceries 4k a week".
  if (amount && perweek && !weekly && !times && !date) {
    if (income) decline();
    const v = amount.value;
    const range: [number, number] = Array.isArray(v) ? v : [v, v];
    const t = cleanTitle(title.replace(/\b(spend|spending|usually|about|around|roughly)\b/gi, " "));
    return [
      {
        proposed: {
          item: {
            id: id(),
            of: null,
            title: sentenceCase(t || "Everyday"),
            when: null,
            hours: 0,
            yes: settled,
            amount: range,
            basis,
          },
          ...currency,
        },
        rhythm: false,
        dated: false,
      },
    ];
  }
  if (perweek && !amount) decline();
  if (amount && Array.isArray(amount.value)) decline();
  const value = amount ? (amount.value as number) * (out ? -1 : 1) : undefined;
  if (!title) {
    if (income) title = "Money in";
    else decline();
  }
  const money = Boolean(amount && (OUT.test(lower) || IN.test(lower) || monthly || dom));

  // Hours: said, well-known, money, or a whole-day thing. Otherwise not sure.
  const multiDay = Boolean(date && (date.to || length));
  // A first word that is not an everyday word is likely a place ("goa with ravi"): whole days. Not a name's.
  const head = title.split(/\s+/)[0] ?? "";
  const place = !kind && !money && !known(head) && !/['’]s$/i.test(head);
  let hours: number | null | undefined;
  if (hoursF) hours = hoursF.hours;
  else if (money) hours = 0;
  else if (kind?.hours != null) hours = kind.hours;
  else if (kind?.whole || multiDay || place || vague?.whole || wholeHint) hours = null;
  else if (amount) hours = 0;
  if (hours === undefined) decline();
  if (timeF && hoursF?.time) decline();
  // A clock time on something that takes whole days: not sure what it is.
  if ((timeF || hoursF?.time) && hours === null) decline();
  const time = hoursF?.time ?? timeF?.time;
  const shownTitle = sentenceCase(time ? `${title}, ${time}` : title);
  const item = (when: Item["when"], extra: Partial<Item> = {}): Item => ({
    id: id(),
    of: null,
    title: shownTitle,
    when,
    ...(hours !== undefined ? { hours } : {}),
    yes: settled,
    ...(value !== undefined ? { amount: value } : {}),
    basis,
    ...extra,
  });
  const linkInfo = link ? { link: { words: link.words, strict: link.strict } } : {};

  // A rhythm.
  if (weekly || times || monthly || (dom && RECURRING.test(lower))) {
    if (date || vague || length) decline();
    if (hours === null && !kind?.whole) decline();
    const from = fromF?.day ?? today;
    const until = untilF?.day ?? (weeks ? iso(num(from) + weeks.n * 7 - 1) : undefined);
    if (until && until < from) decline();
    let rule: Rule;
    if (weekly) rule = { days: weekly.days, from };
    else if (times) rule = { n: times.n, from };
    else {
      if (!dom) decline();
      rule = { at: dom?.at ?? 1, from };
    }
    if (until) rule.until = until;
    const flex = Boolean(times || (weekly && kind?.flex));
    return [
      {
        proposed: { item: item({ rule }, flex ? { flex: true } : {}), ...currency },
        rhythm: true,
        dated: false,
        ...(kind ? { kind } : {}),
        ...linkInfo,
      },
    ];
  }
  if (weeks && !date && !fromF) decline();
  if (untilF) decline();

  // A day of the month with no rhythm word: the next such day.
  let days: Day[] | undefined;
  let to: Day | undefined;
  if (dom) {
    if (date || vague || fromF) decline();
    const t = num(today);
    let d = t;
    while (Number(iso(d).slice(8)) !== dom.at && d - t < 62) d++;
    if (d - t >= 62) decline();
    days = [iso(d)];
  } else if (date) {
    if (fromF) decline();
    days = date.days;
    to = date.to;
  } else if (fromF) {
    days = [fromF.day];
  }
  if (days && length) {
    if (to || days.length > 1) decline();
    to = iso(num(days[0] ?? today) + length.days - 1);
  } else if (days && weeks) {
    if (to || days.length > 1) decline();
    to = iso(num(days[0] ?? today) + weeks.n * 7 - 1);
  }
  if (!days) {
    if (length && !vague) decline();
    return [
      {
        proposed: { item: item(null), ask: "when", ...currency },
        rhythm: false,
        dated: false,
        ...(kind ? { kind } : {}),
        ...linkInfo,
      },
    ];
  }
  if (days.length > 1 && to) decline();
  // More than two weeks of whole days is a trip or a stay. Anything else that long ("training from 4 jan till 21
  // feb") happens on some days, not all of them: taking every day would swallow the weeks, so ask instead.
  if (to && num(to) - num(days[0] ?? to) + 1 > LONGEST_UNBROKEN && !(place || AWAY.test(lower))) decline();
  return days.map((d) => ({
    proposed: { item: item(to && to !== d ? { from: d, to } : { from: d }), ...currency },
    rhythm: false,
    dated: true,
    ...(kind ? { kind } : {}),
    ...linkInfo,
  }));
}

// ---- linking a piece to the want it serves -----------------------------------------------------------------------

const GENERIC = new Set(
  "hours hour time work day days session sessions practice class classes the a an my our new and with for of to in on at"
    .split(" ")
    .filter(Boolean),
);
const nouns = (title: string) =>
  title
    .toLowerCase()
    .replace(/[’']s\b/g, "")
    .split(/[^a-z]+/)
    .filter((w) => w.length > 2 && !GENERIC.has(w));

interface Want {
  id: string;
  title: string;
}

function relates(piece: { title: string; kind?: Kind | undefined }, want: Want, words?: string): boolean {
  const wk = kindOf(want.title);
  const wantNouns = new Set(nouns(want.title));
  if (words) {
    const said = nouns(words);
    if (said.some((w) => wantNouns.has(w) || wantNouns.has(w.replace(/s$/, "")))) return true;
    const saidKind = kindOf(words);
    return Boolean(saidKind?.group && wk?.group === saidKind.group);
  }
  if (piece.kind?.serves && wk?.group === piece.kind.serves) return true;
  return nouns(piece.title).some((w) => wantNouns.has(w));
}

function linkAll(drafts: Draft[], ctx: ReadContext): void {
  const known: Want[] = ctx.items.filter((i) => i.of === null && !i.have && i.amount === undefined);
  const fresh = drafts.filter((d) => d.dated && !d.rhythm && d.proposed.item.amount === undefined);
  for (const d of drafts) {
    const it = d.proposed.item;
    if (!d.rhythm && !d.link) continue;
    if (it.amount !== undefined && !d.link) continue;
    const piece = { title: it.title, kind: d.kind };
    const pick = (ws: Want[]) => ws.filter((w) => w.id !== it.id && relates(piece, w, d.link?.words));
    // Wants in this same sentence come first, then the person's own.
    const here = pick(fresh.map((f) => f.proposed.item));
    const theirs = pick(known);
    const found = here.length ? here : theirs;
    if (found.length === 1 && found[0]) {
      it.of = found[0].id;
      if (d.link) continue;
    } else if (d.link?.strict) {
      decline();
    } else if (d.link) {
      // "for the X" that matches nothing is just part of the title.
      it.title = `${it.title} for the ${d.link.words}`;
    }
  }
}

// ---- everyday typing -----------------------------------------------------------------------------------------------
// What people really type: short forms, slips in month and day names, texting spellings. Each is put right before
// reading, so "23 jan frnd wedding" reads like "23 jan friend wedding". Only whole words that have one meaning are
// here; anything that could be two things ("sat", "mar", "may") is left to the rules that already weigh it.

const SPELLING: Record<string, string> = {};
const spell = (to: string, from: string) => {
  for (const w of from.trim().split(/\s+/)) SPELLING[w] = to;
};
spell("january", "janurary januray janaury jaunary janary janury");
spell("february", "feburary febuary febraury februray feburay febrary februaury");
spell("april", "apirl aprl");
spell("august", "agust augst");
spell("september", "septmber setember sepember septemebr septembr");
spell("october", "ocotber octobr octber");
spell("november", "novmber novembr noveber novemebr");
spell("december", "decmber decemeber dicember decembr decemebr");
spell("monday", "monady mondy");
spell("tuesday", "tuesay teusday tusday tuseday tuesdy");
spell("wed", "weds wednes");
spell("wednesday", "wensday wendsday wednsday wedensday wenesday wednesdy wedesday");
spell("thurs", "thrus thrs");
spell("thursday", "thursady thrusday thurday thursdy thurdsay");
spell("friday", "frday firday fridy fridya");
spell("saturday", "satuday saturdy satday saterday saturady sauturday");
spell("sunday", "sundy sunady");
spell("night", "nite");
spell("nights", "nites");
spell("tonight", "tonite 2nite");
spell("weekend", "wekend weeknd wkend wknd weeekend");
spell("weekends", "wekends weeknds wkends wknds");
spell("week", "wk");
spell("weeks", "wks");
spell("month", "mnth mth");
spell("months", "mnths mths");
spell("tomorrow", "tmrw tmrrw tmr tmw tomorow tommorow tommorrow tomorro 2moro 2mrw 2morrow tmrow");
spell("next", "nxt");
spell("evening", "evng evening");
spell("evenings", "evngs");
spell("morning", "mrng mornin");
spell("mornings", "mrngs");
spell("friend", "frnd frend");
spell("friends", "frnds frends");
spell("birthday", "bday bdy b'day");
spell("birthdays", "bdays");
spell("marathon", "marthon marathn maraton marothon");
spell("wedding", "weding weddin");
spell("appointment", "appt appnt apptmt");
spell("appointments", "appts");
spell("doctor", "doc");
spell("hospital", "hosp");
spell("checkup", "chkup chekup");
spell("about", "abt");
spell("before", "b4");
spell("till", "til");

/** Put right what is surely a slip, keeping the person's capital letter. "w" and "w/" are "with". */
export function tidyTyping(text: string): string {
  return text
    .replace(/(^|\s)w\/\s*/gi, "$1with ")
    .replace(/(?<=\s)w(?=\s)/gi, "with")
    .replace(/[\p{L}\d][\p{L}\d'’]*/gu, (w) => {
      const to = SPELLING[w.toLowerCase().replace(/’/g, "'")];
      if (!to) return w;
      return w[0] === w[0]?.toUpperCase() && /\p{L}/u.test(w[0] ?? "")
        ? (to[0]?.toUpperCase() ?? "") + to.slice(1)
        : to;
    });
}

/**
 * "tues 22 dec", "22 dec, tuesday": the date says it all. The weekday is set aside, and checked against the day that
 * was read: when they disagree, one of them is a slip, and it isn't ours to say which.
 */
function setAsideWeekdays(text: string): { text: string; named: number[] } {
  const named: number[] = [];
  const DATE = String.raw`(?:\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?${MONTH}|${MONTH}\s+\d{1,2})\b`;
  const note = (wd: string) => named.push(weekdayIndex(wd.toLowerCase()));
  const out = text
    .replace(new RegExp(String.raw`(?<!\b(?:every|each)\s+)\b(${WD})\b,?\s+(?=(?:the\s+)?${DATE})`, "gi"), (m, wd) => {
      if (/days$/i.test(wd)) return m;
      note(wd);
      return "";
    })
    .replace(new RegExp(String.raw`(?<date>${DATE}),?\s+\(?(?<wd>${WD})\)?(?=\s*(?:[.!,]|$))`, "gi"), (m, ...g) => {
      const { date, wd } = g.at(-1) as { date: string; wd: string };
      if (/days$/i.test(wd)) return m;
      note(wd);
      return date;
    });
  return { text: out, named };
}

const daysSaid = (w: Item["when"]): Day[] =>
  !w
    ? []
    : "rule" in w
      ? [w.rule.from, w.rule.until].filter((d): d is Day => Boolean(d))
      : [w.from, w.to].filter((d): d is Day => Boolean(d));

/** Read a sentence on the device. Null when not sure: the caller then asks, or sends a masked copy to Claude. */
export function readHere(text: string, ctx: ReadContext): Reading | null {
  const { text: trimmed, named } = setAsideWeekdays(tidyTyping(text.trim()));
  if (!trimmed || trimmed.length > 500) return null;
  // A phone number, a card or a code in the sentence: not something to turn into an item here.
  if (detect(trimmed).length) return null;
  // Money with no figure ("a couple of lakhs"), or a yearly salary ("18 LPA"): nothing here to put on a day.
  if (vagueAmounts(trimmed, findAmounts(trimmed)).length || /\b(?:lpa|ctc|per annum|p\.a\.)(?![a-z])/i.test(trimmed))
    return null;
  const id = ctx.id ?? (() => crypto.randomUUID());
  try {
    const sc = scanFacts(trimmed, ctx.today);
    const question = /\?\s*$/.test(trimmed) || /^\s*(what if|should i|should we|could i|how about)\b/i.test(trimmed);
    const drafts = clauses(trimmed, sc).flatMap((c) => draft(c, ctx.today, question, id));
    if (!drafts.length || drafts.length > 8) return null;
    linkAll(drafts, ctx);
    const said = drafts.flatMap((d) => daysSaid(d.proposed.item.when)).map((d) => weekday(num(d)));
    if (named.some((w) => !said.includes(w))) return null;
    // Lakhs and crores are counted in rupees, whatever the browser is set to.
    const rupees = /(?:\b|\d)(?:lakhs?|lacs?|lkh|crores?)\b/i.test(trimmed);
    const inRupees = (p: Proposed): Proposed =>
      rupees && p.item.amount !== undefined && !p.currency ? { ...p, currency: "INR" } : p;
    return { proposed: drafts.map((d) => inRupees(d.proposed)), read: "here" };
  } catch (e) {
    if (e === DECLINE) return null;
    throw e;
  }
}
