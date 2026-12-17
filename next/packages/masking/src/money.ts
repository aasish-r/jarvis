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
  [/^(?:k|thousand|hazaa?r|hajaa?r|grand|thou)$/i, 1e3],
  // "18 LPA": lakhs a year.
  [/^(?:l|lakhs?|lacs?|lkh|lpa)$/i, 1e5],
  [/^(?:cr|crores?)$/i, 1e7],
  [/^(?:mn|million)$/i, 1e6],
];

const PRE = String.raw`(₹|rs\.?|inr|us\$|s\$|a\$|c\$|\$|usd|€|eur|£|gbp|aed|sgd|aud|cad)\s?`;
// 1,20,000 and 120,000 and 1200 and 1.5
const NUM = String.raw`\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?`;
const MULT = String.raw`\s?(k|thousand|hundred|hazaa?r|hajaa?r|grand|thou|lpa|lakhs?|lacs?|lkh|crores?|cr|mn|million)(?![a-z])|\s?(l)(?![a-z'’])`;
const POST = String.raw`\s?(rupees?|rs\.?|inr|dollars?|bucks|usd|euros?|eur|pounds?|quid|gbp|aed|dirhams?|sgd|aud|cad|\/-|\$|₹|€|£)(?![a-z])`;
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
    /(?<!\d)\d{1,2}:\d\d\s?(?:am|pm|hrs)?(?![\d])/gi,
    // "7.30" is a time only when something says so: "at 7.30", "7.30pm". "cab was 12.50" is money.
    /(?<!\d)\d{1,2}\.\d\d\s?(?:am|pm|hrs)(?![\d\w])/gi,
    /(?<=\b(?:at|by|from|till|until|around|before|after|between|@)\s?)\d{1,2}\.\d\d(?![\d])/gi,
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
/** Number words from a value to its spellings. */
function spellings(by: Record<number, string>): Record<string, number> {
  const out: Record<string, number> = {};
  for (const [n, words] of Object.entries(by)) for (const w of words.split(" ")) out[w] = Number(n);
  return out;
}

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
  dedh: 1.5,
  dhai: 2.5,
  dhaai: 2.5,
  adhai: 2.5,
  arhai: 2.5,
  // 11 to 99, as people type them, with the common spellings.
  ...spellings({
    11: "gyarah gyaarah gyara",
    12: "barah baarah bara",
    13: "terah tera",
    14: "chaudah chaudha chauda",
    15: "pandrah pandra",
    16: "solah sola",
    17: "satrah satra",
    18: "atharah athara attharah",
    19: "unnis unees",
    20: "bees",
    21: "ikkis ikkees",
    22: "bais baees",
    23: "teis",
    24: "chaubis chaubees",
    25: "pachis pachees pachchis",
    26: "chhabbis chabbis",
    27: "sattais sattaees",
    28: "athais athaees",
    29: "untis",
    30: "tees tis",
    31: "iktis",
    32: "battis",
    33: "taintis tetis",
    34: "chauntis",
    35: "paintis paitis",
    36: "chhattis chattis",
    37: "saintis",
    38: "adtis artis",
    39: "untalis",
    40: "chalis chaalis chalees",
    41: "iktalis",
    42: "bayalis",
    43: "taintalis",
    44: "chavalis chauvalis",
    45: "paintalis",
    46: "chhiyalis",
    47: "saintalis",
    48: "adtalis artalis",
    49: "unchas",
    50: "pachas pachaas",
    51: "ikyavan",
    52: "bavan",
    53: "tirpan",
    54: "chauvan",
    55: "pachpan",
    56: "chhappan",
    57: "sattavan",
    58: "athavan",
    59: "unsath",
    60: "saath",
    61: "iksath",
    62: "basath",
    63: "tirsath",
    64: "chausath",
    65: "painsath",
    66: "chhiyasath",
    67: "sarsath",
    68: "adsath",
    69: "unhattar",
    70: "sattar",
    71: "ikhattar",
    72: "bahattar",
    73: "tihattar",
    74: "chauhattar",
    75: "pachhattar",
    76: "chhihattar",
    77: "satattar",
    78: "athhattar",
    79: "unasi",
    80: "assi",
    81: "ikyasi",
    82: "bayasi",
    83: "tirasi",
    84: "chaurasi",
    85: "pachasi",
    86: "chhiyasi",
    87: "sattasi",
    88: "athasi",
    89: "navasi nawasi",
    90: "nabbe nabbey",
    91: "ikyanve",
    92: "banve",
    93: "tiranve",
    94: "chauranve",
    95: "pachanve",
    96: "chhiyanve",
    97: "sattanve",
    98: "athanve",
    99: "ninyanve",
  }),
  shunya: 0,
  sunya: 0,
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
  grand: 1e3,
  thou: 1e3,
  // "18 lpa": lakhs a year, as salaries are said.
  lpa: 1e5,
};
/** Scale words that can stand alone as money beside a currency: "hundred bucks", "lakh rupees". */
const ALONE = new Set(["hundred", "thousand", "lakh", "lakhs", "lac", "lacs", "crore", "crores", "grand", "million"]);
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

/** Hindi number words that are also everyday English or Hindi words ("do", "teen", "saath" is also "with"). */
export const AMBIGUOUS_NUMBER = new Set([
  "do",
  "teen",
  "char",
  "das",
  "bees",
  "saath",
  "tis",
  "bara",
  "tera",
  "sola",
  "bais",
  "tees",
]);

/** The value of one number word ("forty", "tees", "lakh"), or undefined when it is not one. */
export function numberWord(w: string): number | undefined {
  const x = w.toLowerCase();
  return UNIT[x] ?? HINDI[x] ?? SCALE_WORD[x];
}

/** The value of a run of number words, or NaN when it does not add up to one figure. */
function wordValue(ws: string[]): number {
  let total = 0;
  let cur = 0;
  let mul = 1;
  let add = 0;
  let any = false;
  /** After "point", each digit word is the next decimal place: "two point five lakh". */
  let place = 0;
  for (const w of ws) {
    if (w === "and") continue;
    if (w === "point") {
      place = 0.1;
      continue;
    }
    if (place && !(w in SCALE_WORD)) {
      const d = UNIT[w] ?? (/^\d$/.test(w) ? Number(w) : undefined);
      if (d === undefined || d > 9) return Number.NaN;
      cur += d * place;
      place /= 10;
      any = true;
      continue;
    }
    place = 0;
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
        // "hundred bucks", "lakh rupees": a scale word alone, with a currency beside it.
        (ALONE.has(t.w) && besideCurrency(text, toks, i) && !QUANTITY.test(toks[i - 1]?.w ?? "")) ||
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
        (b.w === "and" && (toks[j + 2]?.w ?? "") === "a") ||
        (b.w === "point" && (toks[j + 2]?.w ?? "") in UNIT);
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
    // "1/2 lakh": half of one.
    const frac = /^\d+$/.test(ws[0] ?? "")
      ? /(?<![\w./])(\d{1,2})\/$/.exec(text.slice(0, (run[0] as Tok).start))
      : null;
    const value = wordValue(frac ? [String(Number(frac[1]) / Number(ws[0])), ...ws.slice(1)] : ws);
    if (!Number.isFinite(value) || value <= 0) {
      i = j + 1;
      continue;
    }
    // "a grand opening", "the grand finale": "grand" is money only at the end of a figure, before a small word.
    if (ws.at(-1) === "grand" && after && joined(text, run.at(-1) as Tok, after) && !GRAND_NEXT.test(after.w)) {
      i = j + 1;
      continue;
    }
    const unitAfter = after && UNIT_AFTER.test(after.w);
    const moneyNear = !unitAfter && moneyWordBefore(text, toks, i);
    if (!(hasScale || curBefore || curAfter || moneyNear) || (unitAfter && !hasScale && !curBefore)) {
      i = j + 1;
      continue;
    }
    const start = curBefore && before ? before.start : (run[0] as Tok).start - (frac?.[0].length ?? 0);
    const end = curAfter && after ? after.end : (run.at(-1) as Tok).end;
    const currency = currencyOf(curBefore ? before?.w : curAfter ? after?.w : undefined);
    out.push({ start, end, value, ...(currency ? { currency } : {}), bare: false });
    i = j + 1;
  }
  return out;
}

const GRAND_NEXT =
  /^(?:for|on|to|each|a|per|in|and|or|at|by|from|with|total|all|max|only|is|was|plus|more|less|rupees?|bucks|dollars?)$/;

/** A currency word straight before or after token `i`: "rs hundred", "hundred bucks", "lakh rupees". */
function besideCurrency(text: string, toks: Tok[], i: number): boolean {
  const t = toks[i] as Tok;
  const b = toks[i - 1];
  const a = toks[i + 1];
  return Boolean(
    (b && joined(text, b, t) && CURRENCY_WORD.test(b.w)) || (a && joined(text, t, a) && CURRENCY_WORD.test(a.w)),
  );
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

/** Words that make a sentence about buying: then "for 90" is a price. */
const BUYING =
  /^(?:got|get|getting|bought|buy|buying|buys|paid|pay|paying|spent|spend|cost|costs|order|ordered|booked|book|booking|sold|sell|selling|charged|charge|rented|hired|tickets?|fare)$/;

/** "got a dress for 90": a figure straight after "for", in a clause about buying. */
function boughtFor(text: string, toks: Tok[], i: number): boolean {
  const prev = toks[i - 1];
  if (prev?.w !== "for" || !joined(text, prev, toks[i] as Tok)) return false;
  for (let k = i - 2; k >= 0; k--) {
    const t = toks[k] as Tok;
    if (/[.;!?\n]/.test(text.slice(t.end, (toks[k + 1] as Tok).start))) return false;
    if (BUYING.test(t.w)) return true;
  }
  return false;
}

/** "tickets 60 each", "300 a head", "50 per person": a price per thing. */
function priceEach(text: string, toks: Tok[], i: number): boolean {
  const a = toks[i + 1];
  const b = toks[i + 2];
  if (!a || !joined(text, toks[i] as Tok, a)) return false;
  if (/^(?:each|apiece|pp)$/.test(a.w)) return true;
  return /^(?:a|per)$/.test(a.w) && /^(?:head|person|piece|pop|plate)$/.test(b?.w ?? "");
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
    if (!moneyWordBefore(text, toks, i) && !boughtFor(text, toks, i) && !priceEach(text, toks, i)) continue;
    out.push({ start: t.start, end: t.end, value: Number(t.w), bare: false });
  }
  return out;
}

// ---- money with no figure ----------------------------------------------------------------------------------------
// "a couple of lakhs", "few lakhs", "lakhs of rupees", "a few grand", "hundreds of dollars". There is no figure to
// read, so the reader can't use them, but they say how much, so they never leave readable.

/** Words that are money on their own, whatever is around them. */
const ALWAYS_MONEY = /^(?:lakhs?|lacs?|lkh|crores?|karod|karor|lpa)$/;
/** Money only after a word of quantity ("a few grand") or beside a currency ("thousands of rupees"). */
const MAYBE_MONEY = /^(?:grand|thou|thousands?|hundreds?|hazaa?r|hajaa?r|k)$/;
const QUANTITY = /^(?:a|few|couple|several|some|many|lots?|of|kuch|kai)$/;

/** Money said without a figure. Skips the given spans (figures already found). */
export function vagueAmounts(
  text: string,
  skip: { start: number; end: number }[] = [],
): { start: number; end: number }[] {
  const toks = tokens(text);
  const out: { start: number; end: number }[] = [];
  const free = (t: { start: number; end: number }) => !skip.some((s) => overlaps(s, t));
  for (let i = 0; i < toks.length; i++) {
    const t = toks[i] as Tok;
    if (!free(t)) continue;
    let k = i;
    while (k > 0 && QUANTITY.test((toks[k - 1] as Tok).w) && joined(text, toks[k - 1] as Tok, toks[k] as Tok)) k--;
    let j = i;
    const next = toks[i + 1];
    const after = next?.w === "of" ? toks[i + 2] : next;
    const currencyAfter = Boolean(after && CURRENCY_WORD.test(after.w) && after.start - t.end <= 5);
    if (currencyAfter && after) j = toks.indexOf(after);
    const quantified = k < i && toks.slice(k, i).some((q) => q.w !== "a" && q.w !== "of");
    const money =
      ALWAYS_MONEY.test(t.w) ||
      (MAYBE_MONEY.test(t.w) &&
        (currencyAfter ||
          ((quantified || toks[i - 1]?.w === "a") &&
            !(next && joined(text, t, next) && t.w === "grand" && !GRAND_NEXT.test(next.w)) &&
            !(next && joined(text, t, next) && UNIT_AFTER.test(next.w)))));
    if (!money) continue;
    const span = { start: (toks[k] as Tok).start, end: (toks[j] as Tok).end };
    if (!free(span)) continue;
    out.push(span);
    i = j;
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
  // Hindi digits, as a number is read out: "nau aath chaar paanch".
  shunya: 0,
  sunya: 0,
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
};
/** Read out in pairs, each of these is two digits: "ninety eight", "forty five", "twelve". */
const TENS = new Set(["twenty", "thirty", "forty", "fourty", "fifty", "sixty", "seventy", "eighty", "ninety"]);
const TEENS = new Set([
  "ten",
  "eleven",
  "twelve",
  "thirteen",
  "fourteen",
  "fifteen",
  "sixteen",
  "seventeen",
  "eighteen",
  "nineteen",
]);
const ONES = new Set(["one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]);

interface DigitRun {
  start: number;
  end: number;
  /** How many digits it reads as. */
  n: number;
  /** How many of its pieces were words. */
  words: number;
}

/** Runs of digits read out as words or figures, joined by spaces, commas, dots or hyphens. */
function digitRuns(text: string): DigitRun[] {
  const toks = tokens(text);
  const out: DigitRun[] = [];
  const digitsOf = (w: string) =>
    w in DIGIT_WORD ? 1 : TENS.has(w) || TEENS.has(w) ? 2 : /^\d+$/.test(w) ? w.length : 0;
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
    let tens = false;
    for (; j < toks.length; j++) {
      const c = toks[j] as Tok;
      if (j > i && !/^[\s,.-]*$/.test(text.slice((toks[j - 1] as Tok).end, c.start))) break;
      if (c.w === "double" || c.w === "triple") {
        rep = c.w === "double" ? 2 : 3;
        continue;
      }
      const d = digitsOf(c.w);
      if (!d) break;
      words += /^\d/.test(c.w) ? 0 : 1;
      // "forty five" is two digits, not three.
      if (!(tens && ONES.has(c.w))) n += d * rep;
      tens = TENS.has(c.w);
      rep = 1;
    }
    if (j > i) out.push({ start: t.start, end: (toks[j - 1] as Tok).end, n, words });
    i = Math.max(j, i + 1);
  }
  return out;
}

/** Phone numbers read out as words, "nine eight four five zero one two three four five", in pairs ("ninety eight
 * forty five") or in Hindi ("nau aath chaar paanch"): seven digits or more. */
export function spelledNumbers(text: string): { start: number; end: number }[] {
  return digitRuns(text)
    .filter((r) => r.n >= 7 && r.words >= 3)
    .map(({ start, end }) => ({ start, end }));
}

/** Codes read out in words after a word like code, pin or otp: the code is four four one two seven seven. */
export function spokenCodes(text: string): { start: number; end: number }[] {
  const out: { start: number; end: number }[] = [];
  for (const r of digitRuns(text)) {
    if (r.words === 0 || r.n < 3) continue;
    const before = text.slice(Math.max(0, r.start - 60), r.start).toLowerCase();
    if (
      /\b(?:code|codes|pin|mpin|otp|password|passcode|passwd|pwd|cvv|combination|combo)\b(?:\s+[\p{L}'’]+){0,5}\s*[:=-]?\s*$/u.test(
        before,
      )
    )
      out.push({ start: r.start, end: r.end });
  }
  return out;
}
