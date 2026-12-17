// The masked copy: what a sentence looks like when it leaves the device. Amounts, numbers, contacts, codes and
// names become placeholders such as [[AMT1]]; the real values stay in `values`, in memory on the device.
import { type DetectorType, detect } from "./detectors.ts";
import { type Amount, dateLike, findAmounts, numberWord, spelledNumbers, spokenCodes, vagueAmounts } from "./money.ts";
import { strayNumbers } from "./strict.ts";
import { base, known } from "./words.ts";

export type Why = "name" | "place" | "amount" | "number" | "contact" | "secret" | "you";

/** One stretch of the outgoing copy. `text` is exactly what leaves; `real` is what it stands for, device only. */
export interface Segment {
  text: string;
  hidden: boolean;
  why?: Why;
  real?: string;
}

export interface HiddenValue {
  /** The placeholder, such as `[[AMT1]]`. */
  key: string;
  real: string;
  why: Why;
  /** For amounts: the figure the person meant. */
  amount?: Amount["value"];
  currency?: string;
}

export interface Choices {
  /** Words or phrases the person tapped to hide. Hidden wherever they appear. */
  hidden?: readonly string[];
  /** Names or places the person tapped to show. Amounts, numbers, contacts and codes are never shown. */
  shown?: readonly string[];
}

export interface Masker {
  mask(text: string): { text: string; segments: Segment[] };
  /** Placeholder to real value. Never leaves the device. */
  values: Map<string, HiddenValue>;
}

const PREFIX: Record<Why, string> = {
  amount: "AMT",
  number: "NUM",
  contact: "CONTACT",
  secret: "SECRET", // pragma: allowlist secret
  name: "NAME",
  place: "PLACE",
  you: "HIDDEN",
};
export const PLACEHOLDER = /\[\[(AMT|NUM|CONTACT|SECRET|NAME|PLACE|HIDDEN)(\d{1,3})\]\]/g;

const WHY_OF: Record<DetectorType, Why> = {
  email: "contact",
  upi: "contact",
  phone: "contact",
  otp: "secret",
  password: "secret", // pragma: allowlist secret
  card: "number",
  vid: "number",
  aadhaar: "number",
  aadhaar_masked: "number",
  account_number: "number",
  pan: "number",
  ifsc: "number",
  vehicle: "number",
};
const RANK: Record<Why, number> = { you: 100, secret: 90, contact: 80, number: 70, amount: 60, name: 10, place: 10 };

// A lower-case word after one of these is probably a name or a place: "with ravi", "to goa".
const PLACE_AFTER = new Set(["to", "in", "at", "from", "visit", "visiting", "near", "via", "around"]);
const NAME_AFTER = new Set([
  "with",
  "w", // "w ravi", "w/ ravi"
  "meet",
  "meeting",
  "call",
  "calling",
  "and",
  "&",
  "for",
  "invite",
  "see",
  "pay",
  "paid",
  "paying",
  "owe",
  "owes",
  "lend",
  "lent",
  "borrow",
  "tell",
  "ask",
  "text",
]);
// A word after one of these is a name, whatever its case: "dr sharma", "uncle ravi", "mrs iyer".
const TITLES = new Set(
  `dr doctor mr mrs ms miss prof sir madam uncle aunty auntie aunt chacha chachi mama mami mausi masi bua kaka kaki
  bhabhi bhaiya didi`.split(/\s+/),
);

interface Span {
  start: number;
  end: number;
  why: Why;
  amount?: Amount;
}

const isWordChar = (c: string | undefined) => c !== undefined && /[\p{L}\p{N}]/u.test(c);
/** Literal "[[" or "]]" typed by the person must not look like a placeholder. */
const unbracket = (s: string) => s.replace(/\[\[/g, "[ [").replace(/\]\]/g, "] ]");

function phraseSpans(text: string, phrases: readonly string[]): Span[] {
  const out: Span[] = [];
  const lower = text.toLowerCase();
  for (const raw of phrases) {
    const p = raw.trim().toLowerCase();
    if (!p) continue;
    let i = lower.indexOf(p);
    while (i >= 0) {
      if (!isWordChar(text[i - 1]) && !isWordChar(text[i + p.length]))
        out.push({ start: i, end: i + p.length, why: "you" });
      i = lower.indexOf(p, i + 1);
    }
  }
  return out;
}

function wordSpans(text: string, shown: Set<string>, taken: Span[]): Span[] {
  const words = [...text.matchAll(/[\p{L}][\p{L}\p{M}'’-]*/gu)].map((m) => ({
    w: m[0].replace(/['’-]+$/, ""),
    start: m.index,
  }));
  const out: Span[] = [];
  let lastHidden = -1;
  for (let i = 0; i < words.length; i++) {
    const { w: full, start } = words[i] ?? { w: "", start: 0 };
    const possessive = /['’]s$/i.test(full);
    // "Ravi's" hides "Ravi" and keeps the "'s", so the copy still reads naturally.
    const w = possessive ? full.slice(0, -2) : full;
    const end = start + w.length;
    if (!w || taken.some((t) => t.start < end && start < t.end)) continue;
    if (shown.has(base(w))) continue;
    const prev = i > 0 ? (words[i - 1]?.w.toLowerCase() ?? "") : "";
    // A title is not the name: "dr" stays, "kestrel" after it goes. A number word is the number rule's to judge.
    if (TITLES.has(w.toLowerCase()) || numberWord(w) !== undefined) continue;
    const capital = w[0] !== w[0]?.toLowerCase();
    const afterTrigger =
      PLACE_AFTER.has(prev) || ((prev === "and" || prev === "&") && lastHidden === i - 2) || NAME_AFTER.has(prev);
    // Straight after a hidden word, an unknown word is the rest of the name: "priya iyer", "ravi kumar".
    const pw = words[i - 1];
    const gapBefore = pw ? text.slice(pw.start + pw.w.length, start) : "";
    const afterHidden = lastHidden === i - 1 && gapBefore === " ";
    // "dr sharma", "dr. kestrel", "dr.kestrel"
    const afterTitle = TITLES.has(prev) && /^\.? ?$/.test(gapBefore) && gapBefore !== "";
    // The first word of a sentence, typed in lower case, is as likely a name as anything: "ravi bday sat".
    const opening = /^[\s"'“‘(]*$|[.!?\n]\s*[\s"'“‘(]*$/.test(text.slice(0, start));
    const hide = !known(w) && (capital || possessive || afterTrigger || afterHidden || afterTitle || opening);
    if (!hide) continue;
    // A name directly after another hidden word joins it: "Ravi Kumar" is one placeholder.
    const before = out[out.length - 1];
    const gap = before ? text.slice(before.end, start) : "";
    if (before && lastHidden === i - 1 && /^ $/.test(gap)) {
      before.end = end;
    } else {
      out.push({ start, end, why: PLACE_AFTER.has(prev) ? "place" : "name" });
    }
    lastHidden = i;
  }
  return out;
}

/**
 * The last net under amounts and codes: any run of three or more digits that is not a date, time or year, and any
 * long spaced-out digit sequence ("98 76 54 32 10") that only a phone or an account number would be.
 */
function numberSpans(text: string, taken: { start: number; end: number }[]): Span[] {
  const dates = dateLike(text);
  const out: Span[] = [];
  const free = (s: { start: number; end: number }) => !taken.some((t) => t.start < s.end && s.start < t.end);
  const inDate = (s: { start: number; end: number }) => dates.some((d) => d.start <= s.start && s.end <= d.end);
  // Spans already hidden are blanked first, so digits on either side of them are judged on their own.
  let plain = text;
  for (const t of taken) plain = plain.slice(0, t.start) + "x".repeat(t.end - t.start) + plain.slice(t.end);
  for (const m of plain.matchAll(/\d+(?:[ .,/-]\d+)*/g)) {
    const whole = { start: m.index, end: m.index + m[0].length };
    if (m[0].replace(/\D/g, "").length >= 8 && free(whole) && !inDate(whole)) {
      out.push({ ...whole, why: "number" });
      continue;
    }
    for (const r of m[0].matchAll(/\d{3,}/g)) {
      const s = { start: whole.start + r.index, end: whole.start + r.index + r[0].length };
      if (free(s) && !inDate(s)) out.push({ ...s, why: "number" });
    }
  }
  return out;
}

const TLD = new Set("com in org net co io edu gov me uk us info biz app dev test ai".split(" "));
/** Emails read out: "meera dot iyer at gmail dot com". */
export function spelledEmails(text: string): { start: number; end: number }[] {
  const re =
    /[\p{L}\d_+-]+(?:\s+(?:dot|underscore|\.)\s+[\p{L}\d_+-]+)*\s+(?:at|@)\s+([\p{L}\d-]+(?:\s+(?:dot|\.)\s+[\p{L}\d-]+)+)/giu;
  const out: { start: number; end: number }[] = [];
  for (const m of text.matchAll(re)) {
    const tld = (m[1] ?? "").split(/\s+/).at(-1)?.toLowerCase() ?? "";
    if (TLD.has(tld)) out.push({ start: m.index, end: m.index + m[0].length });
  }
  return out;
}

const overlapsAny = (s: { start: number; end: number }, list: { start: number; end: number }[]) =>
  list.some((f) => f.start < s.end && s.start < f.end);

/** Detector hits, phone numbers and emails spelt out in words, and codes read out after "code" or "pin". */
function contacts(text: string): Span[] {
  const found = detect(text).map((d): Span => ({ start: d.start, end: d.end, why: WHY_OF[d.type] }));
  const codes = spokenCodes(text).map((s): Span => ({ ...s, why: "secret" }));
  const spelled = [...spelledNumbers(text), ...spelledEmails(text)]
    .filter((s) => !overlapsAny(s, found))
    .map((s): Span => ({ ...s, why: "contact" }));
  return [...found, ...codes, ...spelled];
}

/** Money in figures and in words, and money said with no figure ("a couple of lakhs"). */
function moneySpans(text: string, skip: Span[]): Span[] {
  const money = findAmounts(text, skip).map((a): Span => ({ start: a.start, end: a.end, why: "amount", amount: a }));
  const vague = vagueAmounts(text, [...skip, ...money]).map((v): Span => ({ ...v, why: "amount" }));
  return [...money, ...vague];
}

function spansOf(text: string, choices: Choices, shown: Set<string>): Span[] {
  const you = phraseSpans(text, choices.hidden ?? []);
  const found = contacts(text);
  const money = moneySpans(text, found);
  const sure = [...you, ...found, ...money];
  const numbers = numberSpans(text, sure);
  const stray = strayNumbers(text, [...sure, ...numbers]).map((s): Span => ({ ...s, why: "number" }));
  const names = wordSpans(text, shown, [...sure, ...numbers, ...stray]);
  return union([...sure, ...numbers, ...stray, ...names]);
}

/**
 * Overlapping spans become one span, named by the strongest reason. Keeping only the longest would leave the
 * uncovered end of the other in clear ("₹1,20," beside a phone-shaped "000 100 2027").
 */
function union(spans: Span[]): Span[] {
  const out: Span[] = [];
  for (const s of [...spans].sort((a, b) => a.start - b.start || b.end - a.end)) {
    const last = out[out.length - 1];
    if (last && s.start < last.end) {
      const stronger = RANK[s.why] > RANK[last.why];
      out[out.length - 1] = {
        start: last.start,
        end: Math.max(last.end, s.end),
        why: stronger ? s.why : last.why,
        // A figure merged with something else is no longer a clean figure.
        ...(s.end <= last.end && !stronger && last.amount ? { amount: last.amount } : {}),
      };
    } else out.push({ ...s });
  }
  return out;
}

/** The text as `leaks` will see it: each hidden stretch as letters between spaces, at the same length. */
function probe(text: string, spans: Span[]): string {
  let out = text;
  for (const t of spans) {
    const n = t.end - t.start;
    out = out.slice(0, t.start) + (n >= 3 ? ` ${"P".repeat(n - 2)} ` : " ".repeat(n)) + out.slice(t.end);
  }
  return out;
}

/** What `leaks` would find in a probe, as spans to hide. */
function leftover(text: string): Span[] {
  const found = contacts(text);
  const money = moneySpans(text, found).map(({ amount: _, ...s }): Span => s);
  const numbers = numberSpans(text, [...found, ...money]);
  const stray = strayNumbers(text, [...found, ...money, ...numbers]).map((s): Span => ({ ...s, why: "number" }));
  return [...found, ...money, ...numbers, ...stray];
}

/** One masking session: the same real value gets the same placeholder in the sentence and in want titles. */
export function masker(choices: Choices = {}): Masker {
  const values = new Map<string, HiddenValue>();
  const byReal = new Map<string, string>();
  const count: Partial<Record<Why, number>> = {};
  const shown = new Set((choices.shown ?? []).flatMap((s) => [base(s.trim()), ...s.split(/\s+/).map(base)]));

  function keyFor(s: Span, real: string): string {
    const group = s.why === "place" ? "name" : s.why;
    const id = `${group}:${s.amount ? JSON.stringify(s.amount.value) + (s.amount.currency ?? "") : base(real)}`;
    const had = byReal.get(id);
    if (had) return had;
    const n = (count[s.why] ?? 0) + 1;
    count[s.why] = n;
    const key = `[[${PREFIX[s.why]}${n}]]`;
    byReal.set(id, key);
    values.set(key, {
      key,
      real,
      why: s.why,
      ...(s.amount ? { amount: s.amount.value } : {}),
      ...(s.amount?.currency ? { currency: s.amount.currency } : {}),
    });
    return key;
  }

  function mask(text: string): { text: string; segments: Segment[] } {
    let spans = spansOf(text, choices, shown);
    // Hiding a stretch can expose its neighbours ("ravi.k@example.com98 76 54" reads as an email once the digits
    // become a placeholder). Look again at the copy as it will read, until nothing new turns up.
    for (let i = 0; i < 4; i++) {
      const more = leftover(probe(text, spans));
      if (!more.length) break;
      spans = union([...spans, ...more]);
    }
    const segments: Segment[] = [];
    let pos = 0;
    for (const s of spans) {
      if (s.start > pos) segments.push({ text: unbracket(text.slice(pos, s.start)), hidden: false });
      const real = text.slice(s.start, s.end);
      segments.push({ text: keyFor(s, real), hidden: true, why: s.why, real });
      pos = s.end;
    }
    if (pos < text.length) segments.push({ text: unbracket(text.slice(pos)), hidden: false });
    return { text: segments.map((s) => s.text).join(""), segments };
  }

  return { mask, values };
}

/** Put real values back. Null when the text holds a placeholder this session never made. */
export function unmask(text: string, values: Map<string, HiddenValue>): string | null {
  let unknown = false;
  const out = text.replace(PLACEHOLDER, (k) => {
    const v = values.get(k);
    if (!v) unknown = true;
    return v?.real ?? k;
  });
  return unknown ? null : out;
}

/**
 * What a masked copy still gives away, ignoring placeholders: detector hits and money figures. The server refuses
 * any request where this is not empty, and `masker` guarantees it is empty for its own output.
 */
export function leaks(text: string): Why[] {
  const plain = text.replace(PLACEHOLDER, " PH ");
  return [...new Set(leftover(plain).map((s) => s.why))];
}
