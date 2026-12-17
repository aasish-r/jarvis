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
  [/^(?:k|thousand)$/i, 1e3],
  [/^(?:l|lakhs?|lacs?|lkh)$/i, 1e5],
  [/^(?:cr|crores?)$/i, 1e7],
  [/^(?:mn|million)$/i, 1e6],
];

const PRE = String.raw`(₹|rs\.?|inr|us\$|s\$|a\$|c\$|\$|usd|€|eur|£|gbp|aed|sgd|aud|cad)\s?`;
// 1,20,000 and 120,000 and 1200 and 1.5
const NUM = String.raw`\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?`;
const MULT = String.raw`\s?(k|thousand|lakhs?|lacs?|lkh|crores?|cr|mn|million)(?![a-z])|(l)(?![a-z])`;
const POST = String.raw`\s?(rupees?|rs\.?|inr|dollars?|bucks|usd|euros?|eur|pounds?|quid|gbp|aed|dirhams?|sgd|aud|cad|\/-)(?![a-z])`;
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

/** Every figure that is money, by its words or by its size. Skips dates, times and the given spans (detector hits). */
export function findAmounts(text: string, skip: { start: number; end: number }[] = []): Amount[] {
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
