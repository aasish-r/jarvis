// The last rule under amounts, codes and numbers: a word list will always miss some way of saying money ("cab was
// twelve fifty", "coffee 60 with ravi"), so any number left in a sentence is covered unless it is clearly a date,
// a time, a count or a length. Small numbers on their own (one to nine) stay: they are counts far more often than
// anything private, and alone they give nothing away. This over-covers; that costs Claude some meaning, never
// privacy. The README lists what it over-covers.
import { AMBIGUOUS_NUMBER, dateLike, numberWord } from "./money.ts";
import { MONTH_WORDS, WEEKDAY_WORDS } from "./words.ts";

interface Tok {
  w: string;
  start: number;
  end: number;
  kind: "num" | "word" | "other";
}

/** Scale words that are something else when they stand alone ("ok k", "a grand opening", "thou art"). */
const NOT_ALONE = new Set(["k", "cr", "mn", "grand", "thou", "lpa"]);

/** After a number, these make it a length, a count, a time or a date. */
const UNIT = new Set(
  `h hr hrs hour hours min mins minute minutes sec secs second seconds day days night nights week weeks wk wks month
  months mo yr yrs year years weekend weekends weekday weekdays time times x am pm o'clock oclock km kms k m mi mile
  miles kg kgs g lb lbs cm ft feet inch inches l litre litres liter liters ml people person persons ppl pax guest
  guests adult adults kid kids child children friend friends page pages step steps rep reps set sets lap laps
  session sessions class classes lesson lessons run runs game games match matches ticket tickets thing things item
  items piece pieces pcs slot slots seat seats room rooms of more extra other st nd rd th percent per cent mins pm
  episode episodes chapter chapters book books member members player players bottle bottles cup cups glass glasses
  plate plates hand hands round rounds km. mile. hrs. pax.`.split(/\s+/),
);
/** Words between a number and its unit that don't change it: "3 more days", "2 long runs". */
const BETWEEN = new Set(
  "more extra long short big small full whole other new old separate different little quick early late half".split(" "),
);
/** Words ending in "s" that are not things counted. */
const NOT_PLURAL = new Set(
  `is was has his its this thus plus minus less unless us yes bus gas does goes comes costs pays gets makes takes
  needs wants lands arrives remains means says stays leaves starts ends includes covers as always perhaps towards
  afterwards sometimes besides across whereas regardless bonus status campus rupees dollars euros pounds bucks lakhs
  lacs crores thousands hundreds grands quids paise dirhams cents yours ours hers theirs whats thats lets its
  plus.`.split(/\s+/),
);
/** Before a number up to 31, these make it a day or a clock time: "on 21", "at 10", "by the 15". */
const DAY_BEFORE = new Set([
  "on",
  "by",
  "till",
  "until",
  "before",
  "after",
  "from",
  "since",
  "between",
  "at",
  "around",
  "past",
  "@",
]);
const LINK = new Set(["to", "till", "until", "and", "or", "-", "–"]);

const tokenize = (text: string): Tok[] =>
  [...text.matchAll(/\d+(?:[.,]\d+)*|[\p{L}][\p{L}\p{M}'’]*|\S/gu)].map((m) => ({
    w: m[0].toLowerCase(),
    start: m.index,
    end: m.index + m[0].length,
    kind: /^\d/.test(m[0]) ? "num" : /^\p{L}/u.test(m[0]) ? "word" : "other",
  }));

const figureOf = (t: Tok): number | undefined =>
  t.kind === "num" ? Number(t.w.replace(/,/g, "")) : t.kind === "word" ? numberWord(t.w) : undefined;

/** Only spaces, or a hyphen, between two tokens. */
const touching = (text: string, a: Tok, b: Tok) => /^(?: ?- ?| )$/.test(text.slice(a.end, b.start));

/**
 * Numbers left in `text`, outside `taken`, that are not clearly a date, time, count or length: in figures ("60",
 * "2.5"), in words ("twelve fifty", "forty"), in Hindi ("tees", "chalis"). Each run of number words is one span.
 */
export function strayNumbers(
  text: string,
  taken: { start: number; end: number }[] = [],
): { start: number; end: number }[] {
  const toks = tokenize(text);
  const isTaken = (t: { start: number; end: number }) => taken.some((s) => s.start < t.end && t.start < s.end);
  const dates = dateLike(text);
  const inDate = (s: { start: number; end: number }) => dates.some((d) => d.start <= s.start && s.end <= d.end);

  // Which tokens are numbers. Hindi words that are also everyday words count only beside another number.
  const isNum: boolean[] = toks.map(
    (t) =>
      !isTaken(t) &&
      (t.kind === "num" ||
        (t.kind === "word" && numberWord(t.w) !== undefined && !NOT_ALONE.has(t.w) && !AMBIGUOUS_NUMBER.has(t.w))),
  );
  for (let pass = 0; pass < 3; pass++)
    toks.forEach((t, i) => {
      if (isNum[i] || isTaken(t) || t.kind !== "word" || numberWord(t.w) === undefined) return;
      const prev = toks[i - 1];
      const next = toks[i + 1];
      if ((prev && isNum[i - 1] && touching(text, prev, t)) || (next && isNum[i + 1] && touching(text, t, next)))
        isNum[i] = true;
    });

  const out: { start: number; end: number }[] = [];
  let lastKeptTime = -10;
  for (let i = 0; i < toks.length; i++) {
    if (!isNum[i]) continue;
    // The run: numbers joined by a space or hyphen, or by "and" / "point" between two numbers.
    let j = i;
    for (;;) {
      const a = toks[j] as Tok;
      const b = toks[j + 1];
      if (b && isNum[j + 1] && touching(text, a, b)) {
        j++;
        continue;
      }
      const c = toks[j + 2];
      if (
        b &&
        c &&
        JOIN.has(b.w) &&
        isNum[j + 2] &&
        /^ ?$/.test(text.slice(a.end, b.start)) &&
        /^ ?$/.test(text.slice(b.end, c.start))
      ) {
        j += 2;
        continue;
      }
      break;
    }
    const first = toks[i] as Tok;
    const last = toks[j] as Tok;
    const span = { start: first.start, end: last.end };
    // A range ("15-17", "10 to 12") is judged by each end; "twenty three" is one figure.
    const parts: number[] = [];
    let cur = 0;
    let compound = 0;
    for (let k = i; k <= j; k++) {
      const t = toks[k] as Tok;
      const digitsAround = toks[k - 1]?.kind === "num" && toks[k + 1]?.kind === "num";
      if ((RANGE.has(t.w) || (t.w === "and" && digitsAround)) && !isNum[k]) {
        parts.push(cur);
        cur = 0;
        continue;
      }
      if (!isNum[k]) continue;
      cur += figureOf(t) ?? Number.NaN;
      compound++;
    }
    parts.push(cur);
    const small = parts.length === 1 && compound === 1 && Number.isInteger(parts[0]) && (parts[0] ?? 10) < 10;
    const keep = clear(text, toks, i, j, parts, lastKeptTime === i - 2, span, inDate);
    if (keep === "time") lastKeptTime = j;
    if (!keep && !small) out.push(span);
    i = j;
  }
  return out;
}

/** Between two numbers, these keep them one run: "two point five", "fifteen and a half", "15-17", "10 to 12". */
const JOIN = new Set(["and", "point", "-", "–", "to"]);
const RANGE = new Set(["-", "–", "to"]);

/** Why the run of tokens i..j is clearly not private, or false. */
function clear(
  text: string,
  toks: Tok[],
  i: number,
  j: number,
  parts: number[],
  afterTime: boolean,
  span: { start: number; end: number },
  inDate: (s: { start: number; end: number }) => boolean,
): "date" | "time" | "count" | false {
  if (inDate(span)) return "date";
  const first = toks[i] as Tok;
  const last = toks[j] as Tok;
  // Glued to letters: "3x", "21st", "4pm", "5km", "90mins". A unit or an ordinal keeps it; anything else ("4b",
  // "2bhk") is a code of some kind.
  const glued = /^[\p{L}%]+/u.exec(text.slice(last.end))?.[0]?.toLowerCase();
  if (glued) return UNIT.has(glued) || glued === "%" || /^(?:st|nd|rd|th)$/.test(glued) ? "count" : false;
  if (/[\p{L}\d]/u.test(text[first.start - 1] ?? "")) return false;
  // A day and month in figures, "12/01", either half. Not when a scale follows ("1/2 lakh" is money).
  const pair = /(?<![\d/])(\d{1,2})\/(\d{1,2})(?![\d/])(?!\s*(?:lakhs?|lacs?|l|k|crores?|thousand|grand)\b)/gi;
  for (const m of text.matchAll(pair))
    if (m.index <= first.start && last.end <= m.index + m[0].length && Number(m[1]) <= 31 && Number(m[2]) <= 31)
      return "date";
  if (text[last.end] === "%") return "count";

  const next = toks[j + 1];
  const after = next?.kind === "word" && BETWEEN.has(next.w) ? toks[j + 2] : next;
  const prev = toks[i - 1];
  const prev2 = toks[i - 2];
  if (after?.kind === "word") {
    const w = after.w.replace(/[’']s$/, "");
    if (MONTH_WORDS.has(w.replace(/\.$/, ""))) return "date";
    if (UNIT.has(w)) return "count";
    // "the 5th of jan", "21 of feb"
    if (w === "of" && MONTH_WORDS.has(toks[j + 2]?.w ?? "")) return "date";
    // "3 cousins", "2 invites": a plural is a count, unless it is money or a verb.
    if (w.length >= 3 && /s$/.test(w) && !/ss$/.test(w) && !NOT_PLURAL.has(w) && numberWord(w) === undefined)
      return "count";
  }
  const most = Math.max(...parts);
  if (most <= 31 && parts.every(Number.isInteger)) {
    if (prev?.kind === "word" && (MONTH_WORDS.has(prev.w.replace(/\.$/, "")) || WEEKDAY_WORDS.has(prev.w)))
      return "date";
    if (prev?.w === "." && prev2 && MONTH_WORDS.has(prev2.w)) return "date";
    const p = prev?.w === "the" ? prev2 : prev;
    if (p && DAY_BEFORE.has(p.w)) return p.w === "at" || p.w === "@" ? (most <= 24 ? "time" : false) : "time";
    if (afterTime && prev && LINK.has(prev.w) && most <= 24) return "time";
  }
  return false;
}
