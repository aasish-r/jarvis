// Money in a sentence: "28k", "₹64,200", "1.5 lakh", "$2,000", "rent 22000". Shared by the reader (to use the
// figure) and the masker (to hide it), so anything the reader treats as money is also what never leaves.

export interface Amount {
  start: number;
  end: number;
  /** One figure, or a low-high range such as "3-5k". Always positive. */
  value: number | [number, number];
  /** ISO code when the words named one. */
  currency?: string;
  /** True when only the size of the number says it is money ("rent 22000"). */
  bare: boolean;
}

const CURRENCY: [RegExp, string][] = [
  [/^(?:₹|rs\.?|inr|rupees?)$/i, "INR"],
  [/^(?:\$|usd|us\$|dollars?|bucks)$/i, "USD"],
  [/^(?:€|eur|euros?)$/i, "EUR"],
  [/^(?:£|gbp|pounds?|quid)$/i, "GBP"],
  [/^(?:aed|dirhams?)$/i, "AED"],
  [/^(?:sgd|s\$)$/i, "SGD"],
  [/^(?:aud|a\$)$/i, "AUD"],
  [/^(?:cad|c\$)$/i, "CAD"],
];
const SCALE: [RegExp, number][] = [
  [/^hundred$/i, 100],
  [/^(?:k|thousand|hazaa?r|hajaa?r)$/i, 1e3],
  [/^(?:l|lakhs?|lacs?|lkh)$/i, 1e5],
  [/^(?:cr|crores?)$/i, 1e7],
  [/^(?:mn|million)$/i, 1e6],
];

const PRE = String.raw`(₹|rs\.?|inr|us\$|s\$|a\$|c\$|\$|usd|€|eur|£|gbp|aed|sgd|aud|cad)\s?`;
// 1,20,000 and 120,000 and 1200 and 1.5
const NUM = String.raw`\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?`;
const MULT = String.raw`\s?(k|thousand|hundred|hazaa?r|hajaa?r|lakhs?|lacs?|lkh|crores?|cr|mn|million)(?![a-z])|(l)(?![a-z])`;
const POST = String.raw`\s?(rupees?|rs\.?|inr|dollars?|bucks|usd|euros?|eur|pounds?|quid|gbp|aed|dirhams?|sgd|aud|cad|\/-|\$)(?![a-z])`;
const ONE = `(?:${NUM})(?:${MULT})?`;
const AMOUNT = new RegExp(
  String.raw`(?<![\w.,/:-])(?:${PRE})?(${ONE})(?:\s?(?:-|–|to)\s?(${ONE}))?(?:${POST})?(?![\w/])`,
  "giu",
);

const parseNum = (s: string): number => Number(s.replace(/,/g, ""));
function scaleOf(word: string | undefined): number {
  if (!word) return 1;
  for (const [re, n] of SCALE) if (re.test(word.trim())) return n;
  return 1;
}
function currencyOf(word: string | undefined): string | undefined {
  if (!word) return undefined;
  for (const [re, c] of CURRENCY) if (re.test(word.trim())) return c;
  return undefined;
}
/** "28k" -> 28000. The number part and its own scale word. */
function figureOf(part: string): { n: number; scaled: boolean } {
  const m = /^([\d.,]+)\s?([a-z]*)$/i.exec(part.trim());
  if (!m?.[1]) return { n: Number.NaN, scaled: false };
  const scale = scaleOf(m[2] || undefined);
  return { n: Math.round(parseNum(m[1]) * scale * 100) / 100, scaled: scale !== 1 };
}

/** Digit runs that are dates, years or times, never money: 2027-01-15, 12/01/2027, 15 jan 2027, 4:30. */
export function dateLike(text: string): { start: number; end: number }[] {
  const out: { start: number; end: number }[] = [];
  const res = [
    /(?<!\d)20\d\d-\d\d-\d\d(?!\d)/g,
    /(?<![\d/])\d{1,2}\/\d{1,2}\/(?:20)?\d\d(?![\d/])/g,
    /(?<!\d)\d{1,2}[:.]\d\d\s?(?:am|pm|hrs)?(?![\d])/gi,
    // A year beside a month: "jan 2027", "15 january, 2027", "2027 jan".
    /\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?(?:\s+\d{1,2}(?:st|nd|rd|th)?)?,?\s+(20\d\d)(?!\d)/gi,
    /(?<!\d)(20\d\d)\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)/gi,
    /\b(?:in|of|since|year)\s+(20\d\d)(?!\d)/gi,
  ];
  for (const re of res) for (const m of text.matchAll(re)) out.push({ start: m.index, end: m.index + m[0].length });
  return out;
}

const overlaps = (a: { start: number; end: number }, b: { start: number; end: number }) =>
  a.start < b.end && b.start < a.end;

/** Every figure that is money: in digits ("28k", "₹1,20,000", "45$"), in words ("two lakh", "twenty two k", "dhai
 * hazaar"), or a small figure beside a money word ("spent 99 on lunch"). Skips dates, times, counts and the given
 * spans (detector hits). */
export function findAmounts(text: string, skip: { start: number; end: number }[] = []): Amount[] {
  const digits = digitAmounts(text, skip);
  const taken = [...skip, ...digits];
  const words = wordAmounts(text, taken);
  const near = moneyWordFigures(text, [...taken, ...words]);
  return [...digits, ...words, ...near].sort((a, b) => a.start - b.start);
}

function digitAmounts(text: string, skip: { start: number; end: number }[]): Amount[] {
  const dates = dateLike(text);
  const out: Amount[] = [];
  for (const m of text.matchAll(AMOUNT)) {
    const span = { start: m.index, end: m.index + m[0].length };
    if (skip.some((s) => overlaps(s, span))) continue;
    const pre = m[1];
    const first = m[2] ?? "";
    const second = m[5];
    const post = m[8];
    const a = figureOf(first);
    let value: number | [number, number] = a.n;
    let scaled = a.scaled;
    let cut = span.end;
    if (second) {
      const b = figureOf(second);
      const lo = !a.scaled && b.scaled ? a.n * (b.n / parseNum(second.replace(/[^\d.,]/g, ""))) : a.n;
      // Not a real range ("1,20,000-98765"): the first figure stands alone.
      if (!(lo <= b.n)) cut = span.start + m[0].indexOf(first, (pre ?? "").length) + first.length;
    }
    if (second && cut === span.end) {
      const b = figureOf(second);
      // "3-5k": the scale of the second figure applies to the first.
      const lo = !a.scaled && b.scaled ? a.n * (b.n / parseNum(second.replace(/[^\d.,]/g, ""))) : a.n;
      value = [Math.round(lo), b.n];
      scaled ||= b.scaled;
    }
    const currency = currencyOf(pre) ?? (cut === span.end ? currencyOf(post) : undefined);
    const digits = first.replace(/\D/g, "");
    const grouped = /,/.test(first);
    const intPart = first.split(".")[0]?.replace(/\D/g, "") ?? "";
    const bare = !currency && !scaled && !(post === "/-" && cut === span.end);
    // A bare figure counts only when it is big enough to be money and is not a date, time or year.
    if (bare) {
      if (!grouped && intPart.length < 3) continue;
      if (dates.some((d) => overlaps(d, span))) continue;
      if (second && cut === span.end) continue; // "100-200" with no money word: not sure what it is
    }
    if (!digits || (typeof value === "number" && !Number.isFinite(value))) continue;
    if (Array.isArray(value) && !(Number.isFinite(value[0]) && Number.isFinite(value[1]) && value[0] <= value[1]))
      continue;
    // Keep the span tight: no trailing space.
    const raw = text.slice(span.start, cut);
    const end = span.start + raw.trimEnd().length;
    out.push({ start: span.start, end, value, ...(currency ? { currency } : {}), bare });
  }
  return out;
}

// ---- money in words ----------------------------------------------------------------------------------------------
// People write money as words as often as figures, in English and in the Hindi-English mix: "two lakh", "twenty two
// k", "45 hundred", "dhai hazaar", "sawa lakh". These are money as surely as "₹2,00,000" and are hidden the same way.

const UNIT: Record<string, number> = {
  zero: 0,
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
  eleven: 11,
  twelve: 12,
  thirteen: 13,
  fourteen: 14,
  fifteen: 15,
  sixteen: 16,
  seventeen: 17,
  eighteen: 18,
  nineteen: 19,
  twenty: 20,
  thirty: 30,
  forty: 40,
  fourty: 40,
  fifty: 50,
  sixty: 60,
  seventy: 70,
  eighty: 80,
  ninety: 90,
};
/** Hindi number words. Several are also English words ("do", "teen", "char"), so they count only before a scale. */
const HINDI: Record<string, number> = {
  ek: 1,
  do: 2,
  teen: 3,
  char: 4,
  chaar: 4,
  paanch: 5,
  panch: 5,
  chhe: 6,
  chhah: 6,
  saat: 7,
  aath: 8,
  nau: 9,
  das: 10,
  bees: 20,
  pachas: 50,
  pachaas: 50,
  dedh: 1.5,
  dhai: 2.5,
  dhaai: 2.5,
  adhai: 2.5,
  arhai: 2.5,
};
const SCALE_WORD: Record<string, number> = {
  hundred: 100,
  sau: 100,
  thousand: 1e3,
  k: 1e3,
  hazaar: 1e3,
  hazar: 1e3,
  hajar: 1e3,
  hajaar: 1e3,
  lakh: 1e5,
  lakhs: 1e5,
  lac: 1e5,
  lacs: 1e5,
  crore: 1e7,
  crores: 1e7,
  cr: 1e7,
  karod: 1e7,
  karor: 1e7,
  million: 1e6,
  mn: 1e6,
};
const CURRENCY_WORD =
  /^(?:₹|rs\.?|inr|rupees?|rupaye|rupaiye|\$|usd|dollars?|bucks|€|eur|euros?|£|gbp|pounds?|quid|aed|dirhams?)$/i;
/** Words that make the figure beside them money: "spent 99", "pay ravi 50", "owe him fifty", "rent 20". */
const MONEY_WORD =
  /^(?:spent|spend|spending|spends|pay|pays|paid|paying|owe|owes|owed|owing|lend|lends|lent|lending|borrow|borrowed|borrowing|cost|costs|costing|rent|fee|fees|price|priced|bill|budget|salary|emi|tip|tipped|donate|donated|worth|saving|save|saved|deposit|loan|refund|cashback|transfer|transferred)$/i;
/** After a figure, these make it a count, a length or a date, never money: "spent 5 hours", "pay on 5 jan". */
const UNIT_AFTER =
  /^(?:hours?|hrs?|h|mins?|minutes?|secs?|seconds?|days?|nights?|weeks?|wks?|months?|years?|yrs?|times?|x|km|kms|kg|kgs|miles?|m|people|persons?|ppl|guests?|pages?|steps?|reps?|sets?|laps?|weekends?|weekdays?|sessions?|classes|class|lessons?|runs?|games?|matches|match|tickets?|kids?|adults?|friends?|things?|items?|pieces?|pcs|slots?|seats?|rooms?|am|pm|st|nd|rd|th|%|percent|jan|january|feb|february|mar|march|apr|april|may|jun|june|jul|july|aug|august|sep|sept|september|oct|october|nov|november|dec|december|o'clock|oclock|of)$/i;

interface Tok {
  w: string;
  start: number;
  end: number;
}
const tokens = (text: string): Tok[] =>
  [...text.matchAll(/[₹$€£]|\d+(?:\.\d+)?|[\p{L}]+(?:\.(?=\s|$))?/gu)].map((m) => ({
    w: m[0].toLowerCase(),
    start: m.index,
    end: m.index + m[0].length,
  }));
/** Only spaces or a hyphen between two tokens: they belong to one figure. */
const joined = (text: string, a: Tok, b: Tok) => /^[\s-]*$/.test(text.slice(a.end, b.start)) && b.start - a.end <= 3;
const isNumberWord = (w: string) => w in UNIT || w in HINDI || w in SCALE_WORD || /^\d+(?:\.\d+)?$/.test(w);

/** The value of a run of number words, or NaN when it does not add up to one figure. */
function wordValue(ws: string[]): number {
  let total = 0;
  let cur = 0;
  let mul = 1;
  let add = 0;
  let any = false;
  for (const w of ws) {
    if (w === "and") continue;
    if (w === "a" || w === "an") {
      if (cur === 0) cur = 1;
      continue;
    }
    if (w === "half") {
      cur = cur === 0 ? 0.5 : cur + 0.5;
      any = true;
      continue;
    }
    if (w === "sawa") {
      mul = 1.25;
      continue;
    }
    if (w === "saade" || w === "sadhe" || w === "saadhe") {
      add = 0.5;
      continue;
    }
    const s = SCALE_WORD[w];
    if (s !== undefined) {
      const n = (cur === 0 ? 1 : cur) * mul;
      if (s === 100) cur = n * 100;
      else {
        total += n * s;
        cur = 0;
      }
      mul = 1;
      any = true;
      continue;
    }
    const v = UNIT[w] ?? HINDI[w] ?? (/^\d+(?:\.\d+)?$/.test(w) ? Number(w) : undefined);
    if (v === undefined) return Number.NaN;
    cur += v + add;
    add = 0;
    any = true;
  }
  return any ? Math.round((total + cur * mul) * 100) / 100 : Number.NaN;
}

function wordAmounts(text: string, skip: { start: number; end: number }[]): Amount[] {
  const toks = tokens(text);
  const out: Amount[] = [];
  const free = (t: Tok) => !skip.some((s) => overlaps(s, t));
  let i = 0;
  while (i < toks.length) {
    const t = toks[i] as Tok;
    const startsRun =
      free(t) &&
      (t.w in UNIT ||
        t.w in HINDI ||
        t.w === "sawa" ||
        t.w === "saade" ||
        t.w === "sadhe" ||
        t.w === "saadhe" ||
        t.w === "half" ||
        ((t.w === "a" || t.w === "an") && (toks[i + 1]?.w ?? "") in SCALE_WORD) ||
        /^\d+(?:\.\d+)?$/.test(t.w));
    if (!startsRun) {
      i++;
      continue;
    }
    // The longest run of number words joined by spaces, hyphens or "and".
    let j = i;
    while (j + 1 < toks.length) {
      const a = toks[j] as Tok;
      const b = toks[j + 1] as Tok;
      if (!free(b) || !joined(text, a, b)) break;
      const ok =
        isNumberWord(b.w) ||
        b.w === "half" ||
        b.w === "a" ||
        (b.w === "and" && j + 2 < toks.length && isNumberWord((toks[j + 2] as Tok).w || "")) ||
        (b.w === "and" && (toks[j + 2]?.w ?? "") === "a");
      if (!ok) break;
      j++;
    }
    const run = toks.slice(i, j + 1);
    const ws = run.map((r) => r.w);
    const hasScale = ws.some((w) => w in SCALE_WORD);
    const hasWord = ws.some((w) => !/^\d/.test(w));
    // Hindi words that are also English ("do", "teen", "char") count only with a scale word after them.
    const hindiOnly = ws.some((w) => w in HINDI && !(w in UNIT)) && !hasScale;
    const before = toks[i - 1];
    const after = toks[j + 1];
    const curBefore = before && joined(text, before, run[0] as Tok) && CURRENCY_WORD.test(before.w);
    const curAfter = after && joined(text, run.at(-1) as Tok, after) && CURRENCY_WORD.test(after.w);
    // A digits-only run is the digit reader's ("28k", "500"); this one adds only runs with a word in them.
    if (!hasWord || hindiOnly) {
      i = j + 1;
      continue;
    }
    const value = wordValue(ws);
    if (!Number.isFinite(value) || value <= 0) {
      i = j + 1;
      continue;
    }
    const unitAfter = after && UNIT_AFTER.test(after.w);
    const moneyNear = !unitAfter && moneyWordBefore(text, toks, i);
    if (!(hasScale || curBefore || curAfter || moneyNear) || (unitAfter && !hasScale && !curBefore)) {
      i = j + 1;
      continue;
    }
    const start = curBefore && before ? before.start : (run[0] as Tok).start;
    const end = curAfter && after ? after.end : (run.at(-1) as Tok).end;
    const currency = currencyOf(curBefore ? before?.w : curAfter ? after?.w : undefined);
    out.push({ start, end, value, ...(currency ? { currency } : {}), bare: false });
    i = j + 1;
  }
  return out;
}

/** A money word in the three words before token `i`, with nothing but words and spaces between. */
function moneyWordBefore(text: string, toks: Tok[], i: number): boolean {
  for (let k = i - 1; k >= Math.max(0, i - 3); k--) {
    const t = toks[k] as Tok;
    if (/[.,;:!?\n]/.test(text.slice(t.end, (toks[k + 1] as Tok).start))) return false;
    if (MONEY_WORD.test(t.w)) return true;
    if (/^\d/.test(t.w)) return false;
  }
  return false;
}

/** Small figures in digits beside a money word: "spent 99 on lunch", "pay ravi 50", "rent 20 a day". */
function moneyWordFigures(text: string, skip: { start: number; end: number }[]): Amount[] {
  const toks = tokens(text);
  const dates = dateLike(text);
  const out: Amount[] = [];
  for (let i = 0; i < toks.length; i++) {
    const t = toks[i] as Tok;
    if (!/^\d+(?:\.\d+)?$/.test(t.w)) continue;
    if (skip.some((s) => overlaps(s, t)) || dates.some((d) => overlaps(d, t))) continue;
    // Glued to other characters ("4:30", "3x", "21st", "12/01"): a time, a count or a date.
    if (/[\w:/.,-]/.test(text[t.start - 1] ?? "") || /[\w:/]/.test(text[t.end] ?? "")) continue;
    const after = toks[i + 1];
    if (after && joined(text, t, after) && UNIT_AFTER.test(after.w)) continue;
    // One end of a range of times or days ("5-6pm"): left to the date reader.
    if (/^\s*[-–]\s*\d/.test(text.slice(t.end))) continue;
    if (!moneyWordBefore(text, toks, i)) continue;
    out.push({ start: t.start, end: t.end, value: Number(t.w), bare: false });
  }
  return out;
}

// ---- phone numbers spelt out -------------------------------------------------------------------------------------

const DIGIT_WORD: Record<string, number> = {
  zero: 0,
  oh: 0,
  o: 0,
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  five: 5,
  six: 6,
  seven: 7,
  eight: 8,
  nine: 9,
};

/** Phone numbers read out as words, "nine eight four five zero one two three four five": seven digits or more. */
export function spelledNumbers(text: string): { start: number; end: number }[] {
  const toks = tokens(text);
  const out: { start: number; end: number }[] = [];
  const digitsOf = (w: string) => (w in DIGIT_WORD ? 1 : /^\d+$/.test(w) ? w.length : 0);
  let i = 0;
  while (i < toks.length) {
    const t = toks[i] as Tok;
    if (!digitsOf(t.w) && t.w !== "double" && t.w !== "triple") {
      i++;
      continue;
    }
    let j = i;
    let n = 0;
    let words = 0;
    let rep = 1;
    for (; j < toks.length; j++) {
      const c = toks[j] as Tok;
      if (j > i && !/^[\s,.-]*$/.test(text.slice((toks[j - 1] as Tok).end, c.start))) break;
      if (c.w === "double" || c.w === "triple") {
        rep = c.w === "double" ? 2 : 3;
        continue;
      }
      const d = digitsOf(c.w);
      if (!d) break;
      if (c.w in DIGIT_WORD) words++;
      n += d * rep;
      rep = 1;
    }
    if (n >= 7 && words >= 3) out.push({ start: t.start, end: (toks[j - 1] as Tok).end });
    i = Math.max(j, i + 1);
  }
  return out;
}
