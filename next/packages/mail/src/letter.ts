// One mail to the facts it states. Code decides, never a model: a figure counts only when the bank's own words
// point at it, and a mail that is unclear says nothing rather than something wrong.
import type { Day } from "days";
import { htmlToText } from "./html.ts";
import { type Figure, figures, rupees } from "./money.ts";
import { AIRPORTS, cityOf } from "./places.ts";
import { readMarkup } from "./schema.ts";
import { type Sender, senderOf, whoSent } from "./senders.ts";
import { body, domainOf, forwarded, isOtp, nameCase, normalize, payeeWords, sentences } from "./text.ts";
import type { Fact, Letter, Unread } from "./types.ts";
import { addDays, dates, within } from "./when.ts";

type Bare = Fact extends infer F ? (F extends Fact ? Omit<F, "ref" | "source" | "on"> & { on?: Day } : never) : never;
type Spent = Extract<Fact, { kind: "spent" }>;

/** The words a person reads: the HTML's visible text when there is HTML, else the plain part. */
function words(letter: Letter): string {
  const fromHtml = letter.html ? htmlToText(letter.html) : "";
  const t = fromHtml.length >= 40 ? fromHtml : letter.text || fromHtml;
  return normalize(t);
}

// --- Where the sender's own words sit ------------------------------------------------------------------------
// A payee name or a UPI note is written by whoever was paid. Words inside it ("REFUND", "credited", "INR 50000")
// must never decide what the mail says.
const STOP = String.raw`(?=\s+on\s+\d|\s+on\s+[A-Z][a-z]{2}\b|\s+on\s+date|\s*\bref\b|\s*\(|[.;!](?:\s|$)|\s+avl|\s+avbl|\s+via\s|\s+using\s|\n|$)`;
const SPANS = [
  new RegExp(String.raw`\b(?:at|to|by|from)\s+(?:VPA\s+)?(.{1,100}?)${STOP}`, "gi"),
  new RegExp(String.raw`\b(?:UPI|NEFT|IMPS|RTGS|NACH|ACH)(?:-(?:DR|CR))?[/\-](.{0,120}?)${STOP}`, "gi"),
  new RegExp(
    String.raw`\b(?:info|remarks?|narration|description|particulars|note|message)\s*[:\-]\s*(.{0,120}?)${STOP}`,
    "gi",
  ),
  /\(([^()\n]{0,80})\)|"([^"\n]{0,80})"/g,
];
function senderSpans(text: string): [number, number][] {
  const out: [number, number][] = [];
  for (const re of SPANS)
    for (const m of text.matchAll(re)) {
      const inner = m[1] ?? m[2] ?? "";
      const at = (m.index ?? 0) + m[0].lastIndexOf(inner);
      out.push([at, at + inner.length]);
    }
  return out;
}
const inside = (i: number, spans: [number, number][]) => spans.some(([a, b]) => i >= a && i < b);

// --- Verbs that point at a figure ----------------------------------------------------------------------------
type Dir = "debit" | "credit" | "back" | "neutral";
const VERBS: [RegExp, Dir][] = [
  [/\b(?:debited|spent|withdrawn|paid|sent|charged|deducted|purchase|used)\b/gi, "debit"],
  [/\bdebit\b[^.\n]{0,40}?\bof\b/gi, "debit"],
  // "Thank you for using your … Card ending 7712 for Rs 1,249": the charge in the issuer's own words.
  [/\busing\s+your\b[^.\n]{0,60}?\bcard\b[^.\n]{0,30}?\bfor\b/gi, "debit"],
  [/\b(?:credited|received|deposited|added)\b/gi, "credit"],
  [/\bcredit\b[^.\n]{0,40}?\bof\b/gi, "credit"],
  [/\b(?:refund(?:ed)?|revers(?:ed|al)|cash\s*back|chargeback)\b/gi, "back"],
  [/\b(?:txn|transaction|payment|amount|amt)\b(?:\s+of)?/gi, "neutral"],
];
const REACH = 60;

interface Anchor {
  fig: Figure;
  dir: Dir;
  gap: number;
}
function nearest(figs: Figure[], a: number, b: number, reach: number): { fig: Figure; gap: number } | null {
  let best: { fig: Figure; gap: number; side: number } | null = null;
  for (const fig of figs) {
    const [gap, side] = fig.start >= b ? [fig.start - b, 0] : fig.end <= a ? [a - fig.end, 1] : [0, 0];
    if (gap > reach) continue;
    if (!best || gap < best.gap || (gap === best.gap && side < best.side)) best = { fig, gap, side };
  }
  return best;
}

/** Each verb pointing at its nearest figure, skipping words inside the payee's own text. */
function anchors(text: string, figs: Figure[], spans: [number, number][]): Anchor[] {
  const out: Anchor[] = [];
  for (const [re, dir] of VERBS)
    for (const m of text.matchAll(re)) {
      const at = m.index ?? 0;
      if (inside(at, spans)) continue;
      // A verb only reaches across its own sentence.
      const n = nearest(
        figs.filter(
          (f) => !/[.!?]\s+[A-Z]|\n/.test(text.slice(Math.min(f.end, at), Math.max(f.start, at + m[0].length))),
        ),
        at,
        at + m[0].length,
        REACH,
      );
      if (n) out.push({ fig: n.fig, dir, gap: n.gap });
    }
  return out;
}

// --- Accounts ------------------------------------------------------------------------------------------------
const ACCT =
  /\b(a\/?c|acct|account|card)\b(?:\s+(?:no\.?|number|ending(?:\s+(?:with|in))?))?(?:\s*[:\-#|]){0,2}\s*(?:[x*•.]{1,12}\s*)?(\d{3,6})\b|(?:[x*•]{2,}|\.\.)\s?(\d{3,6})\b/gi;
/** "5522 XXXX XXXX 7712": a card number masked in the middle ends in its last group, not its first. */
function lastGroup(text: string, end: number, digits: string): string {
  const more = /^(?:[\s-]*[x*•]{2,})+[\s-]*(\d{3,6})\b/i.exec(text.slice(end, end + 30));
  return (more?.[1] ?? digits).slice(-4);
}
interface Account {
  last: string;
  card: boolean;
  credit: boolean;
  debitCard?: boolean;
}
/** Cash from a machine comes off a debit card, whatever the mail calls the card. */
const ATM = /\batm\b|\bcash\s*(?:wdl|withdrawal)\b|\bwithdrawn\b/i;
/** The account an alert is about: the first one it names, and whether that is a card, by the words right before it. */
function accountIn(text: string, who: Sender): Account | null {
  for (const m of text.matchAll(ACCT)) {
    const at = m.index ?? 0;
    const before = text.slice(Math.max(0, at - 25), at + (m[1] ? m[1].length : 0)).toLowerCase();
    const word = (m[1] ?? "").toLowerCase();
    const isCard = word === "card" || (!m[1] && /\bcard\b[^.\n]{0,12}$/.test(before));
    const isAccount = word !== "" && word !== "card";
    const debitCard =
      isCard &&
      (/debit\s*card/.test(before) || (who.kind === "bank" && ATM.test(text) && !/credit\s*card/i.test(text)));
    const credit =
      isCard && !debitCard && (who.kind === "card" || /credit\s*card/.test(before) || !/debit/.test(before));
    if (!isCard && !isAccount && !/\b(?:a\/?c|acct|account)\b[^.\n]{0,12}$/.test(before)) continue;
    const last = lastGroup(text, at + m[0].length, m[2] ?? m[3] ?? "");
    return { last, card: isCard, credit, ...(debitCard ? { debitCard } : {}) };
  }
  // "your HDFC Bank Credit Card" with no digits still names one card; so does a debit card.
  if (who.kind === "card" || /\byour\b[^.\n]{0,30}\bcredit\s*card\b/i.test(text))
    return { last: "", card: true, credit: true };
  if (/\bdebit\s*card\b/i.test(text)) return { last: "", card: true, credit: false, debitCard: true };
  return null;
}
function label(who: Sender, a: Account): string {
  const tail = a.last ? ` ••${a.last}` : "";
  if (!a.card) return `${who.name} account${tail}`;
  if (a.debitCard) return `${who.name} debit card${tail}`;
  return who.kind === "card" ? `${who.name}${tail}` : `${who.name} card${tail}`;
}

// --- What a payment was for ----------------------------------------------------------------------------------
function counterpart(text: string, dir: "out" | "in"): string {
  const pats =
    dir === "out"
      ? [
          /\bat\s+(.{2,60}?)(?=\s+on\s|\s+via\s|\s+using\s|\.\s|\.$|,|\s+ref|\s+avl|\s+txn|\s*\(|\n|$)/i,
          /\bto\s+(?:VPA\s+)?(.{2,80}?)(?=\s+on\s|\.\s|\.$|\s+ref|\s+avl|\s+UPI|\s+(?:was|is|has|had|were)\s|\s+from\s+(?:your|a\/c|account)\b|\n|$)/i,
          /\bmerchant(?:\s+name)?(?:\s*[:\-|]){1,2}\s*(.{2,60}?)(?=\s*\||\.\s|\.$|,|\n|$)/i,
          /\b(?:info|remarks?)\s*[:-]\s*(.{2,80}?)(?=\.\s|\n|$)/i,
          /\btowards\s+(.{2,60}?)(?=\s+on\s|\s+has\s|\s+is\s|\s+was\s|\.\s|\.$|,|\n|$)/i,
        ]
      : [
          /\b(?:from|by)\s+(?:VPA\s+)?(?!(?:NEFT|IMPS|RTGS|UPI)\b)(.{2,80}?)(?=\s+on\s|\s+to\s+your\b|\s+into\s|\.\s|\.$|\s+ref|\s+avl|\n|$)/i,
          /\b(?:info|remarks?)\s*[:-]\s*(.{2,80}?)(?=\.\s|\n|$)/i,
          /\b(?:NEFT|IMPS|RTGS)\b[\s\-/:]*(?:CR[\s\-/]*)?(?:from\s+)?(.{2,60}?)(?=\s+on\s|\.\s|\.$|\s+ref|\s+avl|\n|$)/i,
        ];
  for (const re of pats) {
    const m = re.exec(text);
    if (m?.[1]) {
      const name = cleanName(m[1]);
      if (name) return name;
    }
  }
  return "";
}

function cleanName(raw: string): string {
  let s = raw.trim();
  // "VPA ravi.s@okicici RAVI S" -> the name after the handle; else the handle itself.
  const vpa = /([a-z0-9._-]{2,})@([a-z]{2,})\s*(.*)$/i.exec(s);
  if (vpa) s = vpa[3]?.trim() || vpa[1] || s;
  s = s
    .replace(/\b(?:a\/c|account)\s+linked\s+to\b/gi, "")
    .replace(/^(?:UPI|NEFT|IMPS|RTGS|NACH|ACH)(?:-(?:DR|CR))?[/\- :]*/i, "")
    .replace(/^[A-Z]{4}0[A-Z0-9]{6}[/\- ]*/, "") // an IFSC code
    .replace(/^\d{6,}[/\- ]*/, "")
    .replace(/[/-]\d{6,}.*$/, "")
    .replace(/\s+(?:on|for|ref|via|using)\b.*$/i, "")
    .replace(/\b(?:sal(?:ary)?|payroll)\b.*$/i, "")
    .replace(/\b(?:pvt\.?|private|ltd\.?|limited|llp|inc\.?)(?=\s|$).*$/i, "")
    .replace(/^as\s+refund\s+(?:from|by)\s+/i, "")
    .replace(/^(?:beneficiary|payee|merchant)\s+/i, "")
    .replace(/[\s,;:.\-/|]+$/, "")
    .trim();
  // "your account", "the beneficiary", "account XX4821": the bank's words about the person, never a payee.
  if (/^(?:your|the|my|our|this|its|account|a\/c|acct|card)\b/i.test(s)) return "";
  if (!/[a-z]/i.test(s) || s.length > 50) return "";
  return payeeWords(s);
}

const SELF =
  /\b(?:self|own\s+(?:a\/?c|account)|sweep|fixed\s+deposit|recurring\s+deposit|\bfd\b|\brd\b|to\s+your\s+\w+\s+(?:a\/?c|account))\b/i;
const INVEST =
  /\b(?:sip|mutual\s+fund|\bmf\b|zerodha|groww|kuvera|indmoney|upstox|iccl|indian\s+clearing|clearing\s+corp|nse\s+clearing|\bamc\b|nps|ppf|coin)\b/i;
const BILL =
  /\b(?:emi|loan|insurance|premium|electricity|broadband|postpaid|bbps|bill\s*pay|bescom|tata\s+power|airtel|jio|netflix|spotify|rent)\b/i;
const CARD_PAY = /\b(?:credit\s*card|card\s*(?:bill|payment|dues)|cc\s*(?:bill|payment)|cred\b|towards\s+your\s+card)/i;
const FASTAG = /\bfas\s?tag\b/i;

const MARKETING_BEFORE =
  /\b(?:up\s*to|upto|worth|win|won|as\s+low\s+as|starting\s+(?:at|from)|from\s+just|flat|save|off|discount|limit\s+of|pre-?approved|eligible(?:\s+for)?|loan\s+of|offer\s+of|get)\s*$/i;
/** A mail selling something. Its figures are never the person's money. */
export const MARKETING =
  /\b(?:pre-?approved|apply\s+now|offer\s+(?:valid|ends)|limited\s+(?:period|time)|book\s+now|fares?\s+(?:from|starting)|starting\s+(?:at|from)|as\s+low\s+as|sale\s+(?:is\s+)?(?:on|live|ends)|exclusive\s+(?:offer|deal)|(?:flat|upto|up\s+to)\s+(?:₹|rs\.?|inr)?\s?\d[\d,]*\s*(?:%|off|cashback)|\d+%\s+off|grab\s+(?:the|this|your)|hurry|don.t\s+miss)\b/i;
const NOT_BALANCE_BEFORE =
  /\b(?:wallet|fas\s?tag|tag|paytm|amazon\s*pay|points?|rewards?|loan|outstanding|limit|credit|card|coins?|gift)\b[^.\n]{0,25}$/i;
const LIMIT_BEFORE = /\b(?:limit|lmt|outstanding|total\s+due|min(?:imum)?\.?\s+(?:amount\s+)?due)\b[^.\n]{0,20}$/i;
const FAILED =
  /\b(?:failed|declined|unsuccessful|could\s+not\s+be\s+(?:processed|completed)|was\s+not\s+successful|(?:has\s+been|was|were|got)\s+rejected|dishonou?red|bounced)\b/i;
/** A failed payment that says outright that no money left. */
const NOT_DEBITED =
  /\b(?:not\s+(?:been\s+)?(?:debited|deducted|charged)|no\s+(?:money|amount|funds?)\s+(?:was|were|has\s+been|have\s+been|is)\s+(?:debited|deducted|charged))\b/i;
/** Money promised back, not yet back. */
const WILL_COME_BACK =
  /\b(?:will|shall|would)\s+(?:be\s+)?(?:auto[\s-]?)?(?:reversed|refunded|credited(?:\s+back)?|returned)\b|\bto\s+be\s+(?:reversed|refunded)\b|\brevers(?:al|ed)\s+within\b/i;
/** Said in the past: the money is back, not promised ("will be credited within 5 days" is not back yet). */
const BACK_PAST =
  /\b(?:has|have|had)\s+been\s+(?:auto[\s-]?)?(?:reversed|refunded|credited)\b|\b(?:was|were|is|got)\s+(?:reversed|refunded|credited)\b|\bcredited\s+(?:back|a\s+refund|the\s+refund|your\s+refund)\b|\bwe(?:’|')?(?:ve|\s+have)\s+(?:credited|refunded|reversed)\b|\bchargeback\b|^\s*(?:rs\.?|inr|₹)\s*[\d,.]+\s+(?:credited|refunded|reversed)\b/im;
/** Money that has come back: a reversal, a refund, a chargeback, said as the bank's own verb (a payee called
 *  "REFUND" is not one). */
const BACK_DONE =
  /\b(?:has|have|had)\s+been\s+(?:auto[\s-]?)?(?:reversed|refunded|credited\s+back)\b|\b(?:was|were|is|got)\s+(?:reversed|refunded)\b|\bas\s+(?:a\s+)?(?:reversal|refund)\b|\b(?:reversal|refund)\s+(?:of|for|credit)\b|\bcredited\s+(?:a\s+|the\s+|your\s+)?refund\b|\brefund\s+(?:amount\s+)?(?:of\s+)?(?:rs\.?|inr|₹)|\bcredited\s+back\b|\bchargeback\b/i;
/** A purchase spread into instalments: already charged once, its instalments come in the card bills. */
export const EMI_CONVERT =
  /\bconvert(?:ed|ing)?\s+(?:in)?to\s+(?:\d+\s+)?(?:easy\s+|no[\s-]cost\s+)?emis?\b|\bemi\s+conversion\b|\bconverted\b[^.\n]{0,50}\bemis?\b/i;
const FUTURE =
  /\b(?:will|shall|’ll|'ll)\s+be\s+(?:debited|credited|charged|deducted|presented|auto[\s-]?debited)\b|\b(?:is|are)\s+scheduled\b|\bupcoming\b|\breminder\b|\bis\s+due\b/i;
const BAL_WORD =
  /\b(?:avl\.?\s*bal(?:ance)?|avbl\.?\s*bal(?:ance)?|available\s+bal(?:ance)?|a\/c\s+bal(?:ance)?|account\s+bal(?:ance)?|closing\s+bal(?:ance)?|clear\s+bal(?:ance)?|bal(?:ance)?)\b/gi;
const TX_VERB = /\b(?:debited|credited|spent|withdrawn|paid|sent|received|deposited|transferred)\b/i;
const SENTENCE_BREAK = /[.!?]\s+[A-Z]|\n/;

function txDay(text: string, on: Day): Day {
  const near = dates(text, on, "past").find((d) => within(d.day, addDays(on, -10), addDays(on, 1)));
  return near?.day ?? on;
}

/** The day money came back: the date written after the word that says so, else the mail's own day. */
function backDay(text: string, on: Day): Day {
  const m = /\b(?:revers(?:ed|al)|refund(?:ed)?|credited(?:\s+back)?)\b/i.exec(text);
  if (!m) return on;
  const after = text.slice((m.index ?? 0) + m[0].length, (m.index ?? 0) + m[0].length + 60);
  const d = dates(after, on, "past")[0];
  return d && within(d.day, addDays(on, -10), addDays(on, 1)) ? d.day : on;
}

/** The text with the payee's own words blanked out, positions kept. */
function blank(text: string, spans: [number, number][]): string {
  const cs = [...text];
  for (const [a, b] of spans) for (let i = a; i < b && i < cs.length; i++) cs[i] = " ";
  return cs.join("");
}

/** The figure a balance word points at, with its sign. Null when there is none or its sign can't be read. */
function balanceAt(text: string, at: number, end: number, figs: Figure[]): { fig: Figure; value: number } | null {
  // The first figure after the word, in the same sentence, with no payment verb between: "the balance in your
  // account ending 9035 as on 15-Dec is Rs 2,40,500.00". Or one right before it: "Rs 5,000 Avl Bal".
  const next = figs.find((f) => f.start >= end);
  let fig: Figure | undefined;
  if (next && next.start - end <= 90) {
    const between = text.slice(end, next.start);
    if (!SENTENCE_BREAK.test(between) && !TX_VERB.test(between)) fig = next;
  }
  if (!fig) fig = nearest(figs, at, end, 15)?.fig;
  if (!fig) return null;
  const tail = text.slice(fig.end, fig.end + 12);
  // "Dr/Cr", or a minus beside "Cr": the sign is not clear, so it is not read.
  if (/^\s*(?:dr\s*\/\s*cr|cr\s*\/\s*dr)\b/i.test(tail) || (fig.minus && fig.side === "cr")) return null;
  const below = fig.minus || fig.side === "dr" || fig.side === "od" || /^\s*-(?![\w])/.test(tail);
  return { fig, value: below ? -fig.value : fig.value };
}

/** A bank or card alert: one payment in or out, and the balance it states. */
function readAlert(text: string, who: Sender, on: Day): Bare[] {
  if (EMI_CONVERT.test(text)) return [];
  const spans = senderSpans(text);
  const own = blank(text, spans);
  const backDone = BACK_DONE.test(text) && BACK_PAST.test(text);
  const willBack = !backDone && WILL_COME_BACK.test(text);
  const failed = !backDone && FAILED.test(text);
  // A failed payment moved nothing, unless its debit is to come back: then it only cancels that debit.
  if (failed && (NOT_DEBITED.test(text) || !willBack)) return [];
  // One still to come has not moved yet: that is a due, read elsewhere. A refund promised is not back yet.
  if (!failed && !backDone && (FUTURE.test(text) || willBack)) return [];
  let acct = accountIn(text, who);
  // An alert that names no account still tells of one: the bank's account, called by the bank's name.
  if (!acct && who.kind === "bank" && !MARKETING.test(text)) acct = { last: "", card: false, credit: false };
  if (!acct) return [];
  const money = rupees(text).filter((f) => {
    const before = text.slice(Math.max(0, f.start - 30), f.start);
    return !MARKETING_BEFORE.test(before) && !LIMIT_BEFORE.test(before);
  });
  const figs = money.filter((f) => f.side !== "dr" && f.side !== "od" && !f.minus);
  const out: Bare[] = [];

  // The balance: a balance word pointing at a figure, on a bank account, not a wallet, tag, limit or loan.
  const balances = new Map<Figure, number>();
  if (who.kind === "bank" && !acct.card) {
    for (const m of text.matchAll(BAL_WORD)) {
      const at = m.index ?? 0;
      if (inside(at, spans)) continue;
      if (NOT_BALANCE_BEFORE.test(text.slice(Math.max(0, at - 30), at + m[0].length))) continue;
      const b = balanceAt(text, at, at + m[0].length, money);
      if (b) balances.set(b.fig, b.value);
    }
  }
  const bal = [...new Set(balances.values())];
  if (bal.length === 1 && !FASTAG.test(text) && !failed) {
    const fig = [...balances.keys()][0] as Figure;
    const asOf = /as\s+(?:of|on)\s+(?:yesterday,?\s+)?(.{4,20})/i.exec(
      text.slice(Math.max(0, fig.start - 80), fig.end + 40),
    );
    const day = asOf ? dates(asOf[1] ?? "", on, "past")[0]?.day : undefined;
    const balDay = day && within(day, addDays(on, -7), on) ? day : on;
    out.push({ kind: "balance", account: label(who, acct), amount: bal[0] as number, on: balDay });
  }

  // The payment: every verb that points at a figure, with balance figures set aside.
  const all = anchors(text, figs, spans).filter((a) => !balances.has(a.fig));
  let tx = all.filter((a) => a.dir !== "neutral");
  // A card alert that only says "Transaction Amount" is a charge: cards move one way unless they say otherwise.
  if (!tx.length && (acct.credit || backDone || failed)) tx = all;
  const values = [...new Set(tx.map((a) => a.fig.value))];
  if (values.length !== 1) return out;
  const value = values[0] as number;
  const mine = tx.filter((a) => a.fig.value === value).sort((a, b) => a.gap - b.gap);
  const dir = mine[0]?.dir ?? "neutral";
  if (FASTAG.test(text) && !/recharg|top[\s-]?up/i.test(text)) return out; // a toll comes out of the tag, not the bank

  // Money back, or a failed payment's debit to come back: it cancels spending, never adds to it. The day is
  // the day it came back, never the day of the payment it undoes ("debited earlier on 05-12").
  if (failed || backDone) {
    const back = failed
      ? "failed"
      : /\brefund/i.test(text.replace(/\bfailed\b/gi, "")) && !/\brevers/i.test(text)
        ? "refund"
        : "reversal";
    // A failed payment's payee is named before the word that says it failed, never in what follows.
    const told = failed ? text.slice(0, FAILED.exec(text)?.index ?? text.length) : text;
    const where =
      (failed ? counterpart(told, "out") : counterpart(text, "in") || counterpart(text, "out")) ||
      (back === "refund" ? "Refund" : back === "failed" ? "Failed payment" : "Reversal");
    out.push({
      kind: "spent",
      amount: -value,
      where,
      account: label(who, acct),
      back,
      on: failed ? txDay(text, on) : backDay(text, on),
    });
    return out;
  }
  const day = txDay(text, on);
  if (acct.credit && BILL_TALK.test(text)) return out;
  if (dir === "back") return out; // "cashback" alone, with no word of money coming back: not read
  if (dir === "credit") {
    if (acct.credit) {
      // Money into a credit card is a bill paid, never income.
      if (/\bpayment\b/i.test(text))
        out.push({
          kind: "paid",
          what: who.kind === "card" ? `${who.name} bill` : `${who.name} card bill`,
          amount: value,
          account: label(who, acct),
          on: day,
        });
      return out;
    }
    const from = counterpart(text, "in");
    const salary = /\b(?:sal(?:ary)?|payroll)\b/i.test(text);
    const interest = /\binterest\b/i.test(own);
    // Money from the person's own other account is not income. "Credited to your … a/c" says only where it went.
    if (SELF.test(from) || SELF.test(text.replace(/\bto\s+your\s+\w+(?:\s+\w+)?\s+(?:a\/?c|account)\b/gi, "")))
      return out;
    out.push({
      kind: "income",
      amount: value,
      from: from || (salary ? "Salary" : interest ? "Interest" : "Money in"),
      account: label(who, acct),
      ...(salary ? { salary: true } : {}),
      on: day,
    });
    return out;
  }
  const where = counterpart(text, "out");
  if (!acct.credit && (CARD_PAY.test(where) || CARD_PAY.test(text.replace(/\bfrom\s+your\b.*?\bcard\b/i, "")))) {
    out.push({ kind: "paid", what: "Card bill", amount: value, account: label(who, acct), on: day });
    return out;
  }
  const sort: Spent["sort"] = SELF.test(where)
    ? "self"
    : INVEST.test(`${where} ${text}`)
      ? "invest"
      : BILL.test(where)
        ? "bill"
        : undefined;
  out.push({
    kind: "spent",
    amount: value,
    where: where || (FASTAG.test(text) ? "FASTag recharge" : ATM.test(text) ? "Cash" : "Payment"),
    account: label(who, acct),
    ...(sort ? { sort } : {}),
    on: day,
  });
  return out;
}

// --- Card bills ----------------------------------------------------------------------------------------------
const TOTAL_LABEL =
  /\b(?:total\s+(?:amount\s+|amt\.?\s+)?(?:due|payable|outstanding)|total\s+outstanding|statement\s+balance|closing\s+balance|new\s+balance|amount\s+payable|total\s+dues)\b/gi;
const MIN_LABEL = /\bmin(?:imum)?\.?\s+(?:amount\s+|amt\.?\s+|payment\s+)?(?:due|payable)\b/gi;
const BILL_WORDS =
  /\b(?:total\s+(?:amount\s+|amt\.?\s+)?(?:due|payable|outstanding)|min(?:imum)?\.?\s+(?:amount\s+|amt\.?\s+|payment\s+)?(?:due|payable)|statement\s+balance|closing\s+balance\b[^.\n]{0,80}\bdue)\b/i;
/** A card mail about a bill, not a payment: whatever it says, its figures are never a charge. */
const BILL_TALK =
  /\b(?:due\s+date|payment\s+due|min(?:imum)?\.?\s+(?:amount|amt|payment)\s+due|statement\s+(?:is\s+)?(?:ready|generated))\b/i;
const DUE_LABEL =
  /\b(?:(?:payment\s+)?due\s+(?:date|by|on)|pay(?:ment)?\s+by|last\s+date(?:\s+(?:for|of)\s+payment)?)\b/gi;

/** Where each card a statement names first appears, one place per card. */
function cardsIn(text: string, who: Sender): number[] {
  const seen = new Map<string, number>();
  for (const m of text.matchAll(ACCT)) {
    const at = m.index ?? 0;
    const before = text.slice(Math.max(0, at - 25), at + (m[1] ? m[1].length : 0)).toLowerCase();
    const isCard =
      (m[1] ?? "").toLowerCase() === "card" || (!m[1] && (/\bcard\b[^.\n]{0,12}$/.test(before) || who.kind === "card"));
    const last = lastGroup(text, at + m[0].length, m[2] ?? m[3] ?? "");
    if (isCard && last && !seen.has(last)) seen.set(last, at);
  }
  return [...seen.values()].sort((a, b) => a - b);
}

/** A card statement: the total due and its date. The minimum due is never the bill. Null: not a card bill. When it
 *  names several cards, each card's part is read alone, and every one must read or none is. */
function readCardBill(text: string, subject: string, who: Sender, on: Day): Bare[] | null {
  const all = `${subject}\n${text}`;
  const isCard = who.kind === "card" || /credit\s*card/i.test(all) || (/\bcard\b/i.test(all) && /statement/i.test(all));
  // Any total or minimum due marks a bill: such a mail is read as a bill or not at all, never as a payment.
  if (!isCard || !BILL_WORDS.test(text)) return null;
  const at = cardsIn(text, who);
  if (at.length < 2) return oneCardBill(text, who, on);
  const out: Bare[] = [];
  for (let k = 0; k < at.length; k++) {
    const part = oneCardBill(text.slice(at[k], at[k + 1] ?? text.length), who, on);
    if (part.length !== 1) return [];
    out.push(...part);
  }
  return out;
}

function oneCardBill(text: string, who: Sender, on: Day): Bare[] {
  const labels = [...text.matchAll(TOTAL_LABEL), ...text.matchAll(MIN_LABEL), ...text.matchAll(DUE_LABEL)]
    .map((m) => ({ at: m.index ?? 0, end: (m.index ?? 0) + m[0].length }))
    .sort((a, b) => a.at - b.at);
  const nextLabel = (from: number) => labels.find((l) => l.at >= from)?.at ?? Number.POSITIVE_INFINITY;
  const figs = rupees(text);
  const totals = new Set<number>();
  for (const m of text.matchAll(TOTAL_LABEL)) {
    const end = (m.index ?? 0) + m[0].length;
    const fig = figs.find((f) => f.start >= end && f.start - end <= 40);
    // Another label between the words and the figure means the layout lost the pairing: say nothing.
    if (!fig || fig.start > nextLabel(end)) continue;
    if (fig.side === "cr") return [];
    totals.add(fig.value);
  }
  const dueDays = new Set<Day>();
  for (const m of text.matchAll(DUE_LABEL)) {
    const end = (m.index ?? 0) + m[0].length;
    const d = dates(text.slice(end, end + 40), on, "future")[0];
    if (!d || end + d.start > nextLabel(end)) continue;
    dueDays.add(d.day);
  }
  if (totals.size !== 1 || dueDays.size !== 1) return [];
  const amount = [...totals][0] as number;
  const due = [...dueDays][0] as Day;
  if (amount <= 0 || due < on) return [];
  const acct = accountIn(text, who) ?? { last: "", card: true, credit: true };
  const card = label(who, { ...acct, card: true, credit: true, debitCard: false });
  return [{ kind: "due", what: `${card} bill`, amount, due, account: card }];
}

// --- Bills, EMIs, SIPs, premiums and renewals still to come --------------------------------------------------
const DUE_CUE =
  /\b(?:emi|instal(?:l)?ment|premium|sip|subscription|membership|renew(?:al|s|ed)?|auto[\s-]?(?:debit|pay)|bill|due|mandate|(?:will|’ll|'ll)\s+be\s+(?:debited|charged|deducted|presented))\b|\bplease\s+pay\b|\bpay\s+(?:(?:rs\.?|inr|₹)\s*[\d,.]+(?:\/-)?\s+)?by\b|\bamount\s+payable\b/i;
const PAST =
  /\b(?:has\s+been|was|have\s+been)\s+(?:debited|paid|charged|received|deducted|processed)\b|\bsuccessful(?:ly)?\b|\bthank\s+you\s+for\s+(?:your\s+)?payment\b/i;
/** A sentence that names the whole sum to pay, charges and all. */
const WHOLE_SUM =
  /\bplease\s+pay\b|\bpay\s+(?:rs\.?|inr|₹)|\btotal\b|\bpayable\b|\boutstanding\b|\bincluding\b|\binclusive\b/i;
/** A price change told ahead: not a bill, unless the mail also says when it is charged. */
export const PRICE_NOTICE =
  /\b(?:price|pricing|tariff|plan\s+(?:fee|price))\b[^.\n]{0,40}\b(?:chang|updat|increas|revis|go(?:es|ing)\s+up)|\bwill\s+(?:now\s+)?cost\b|\bnew\s+(?:price|tariff|rate)s?\b|\bupdating\s+(?:the\s+|your\s+)?price\b/i;
const CHARGED_ON =
  /\bwill\s+be\s+(?:charged|debited|billed|auto[\s-]?debited)\b|\brenews?\s+on\b|\bdue\s+(?:on|by|date)\b|\bnext\s+billing\s+date\s+is\b/i;
/** A charge or fee told as already owed, not one that may come ("applicable if paid after the due date"). */
const CHARGE_BEFORE = /\b(?:charges?|fees?|penalty|penal\s+interest)\b(?:\s+(?:of|amounting\s+to))?\s*$/i;
const APPLIED = /\b(?:apply|applies|applied|levied|added|charged|debited|imposed|payable)\b/i;
const MAYBE =
  /\b(?:if|in\s+case|to\s+avoid|avoid|otherwise|may|might|could|will\s+(?:be\s+)?(?:levied|charged|applied|apply|attract))\b/i;

function whatOf(s: string, who: Sender): string | null {
  return /\bemi\b|instal(?:l)?ment/i.test(s)
    ? `${who.name} EMI`
    : /\bsip\b/i.test(s)
      ? `${who.name} SIP`
      : /\bpremium\b/i.test(s) && (who.kind === "insurance" || /\bpolic(?:y|ies)\b/i.test(s))
        ? `${who.name} premium`
        : /subscription|membership|renew|plan\b/i.test(s)
          ? who.name
          : /\bbill\b/i.test(s)
            ? `${who.name} bill`
            : null;
}

function readDueSentence(s: string, whole: string, who: Sender, on: Day): (Bare & { sum: boolean }) | null {
  const figs = rupees(s).filter((f) => {
    const before = s.slice(Math.max(0, f.start - 30), f.start);
    // A late fee, a penalty or a minimum is never the bill; a membership fee is.
    const aside =
      /\b(?:late|penalty|penal|bounce|overdue|minimum|min\.?)\b[^.]{0,20}$/i.test(before) ||
      (/\b(?:charges?|fees?)\s+(?:of\s+)?$/i.test(before) &&
        !/\b(?:membership|subscription|plan|annual|monthly|renewal)\s+fees?\s+(?:of\s+)?$/i.test(before));
    return !aside && !MARKETING_BEFORE.test(before);
  });
  const values = [...new Set(figs.map((f) => f.value))];
  const days = [...new Set(dates(s, on, "future").map((d) => d.day))].filter((d) => d >= on && d <= addDays(on, 120));
  if (values.length !== 1 || days.length !== 1) return null;
  const what = whatOf(s, who) ?? whatOf(whole, who) ?? `${who.name} bill`;
  return { kind: "due", what, amount: values[0] as number, due: days[0] as Day, sum: WHOLE_SUM.test(s) };
}

/** Charges the mail says are already owed ("Bounce charges of Rs 590 apply"), to add to a due that leaves them out. */
function chargesIn(text: string): number {
  let sum = 0;
  for (const s of sentences(text)) {
    if (!APPLIED.test(s) || MAYBE.test(s)) continue;
    for (const f of rupees(s)) if (CHARGE_BEFORE.test(s.slice(Math.max(0, f.start - 40), f.start))) sum += f.value;
  }
  return Math.round(sum * 100) / 100;
}

function readDue(text: string, who: Sender, on: Day): Bare[] {
  // A purchase turned into instalments, or a price change told ahead, is not a bill to pay.
  if (EMI_CONVERT.test(text) || (PRICE_NOTICE.test(text) && !CHARGED_ON.test(text.replace(PRICE_NOTICE, ""))))
    return [];
  const whole = text.replace(/\n/g, " ");
  const found: (Bare & { sum: boolean })[] = [];
  for (const s of sentences(text)) {
    if (!DUE_CUE.test(s) || PAST.test(s)) continue;
    const one = readDueSentence(s, whole, who, on);
    if (one) found.push(one);
  }
  // The same due told twice in one mail is one due; two different ones means it is unclear.
  const keys = new Set(found.map(({ sum: _s, ...f }) => JSON.stringify(f)));
  let one: (Bare & { sum: boolean }) | null = null;
  if (keys.size === 1) one = found[0] ?? null;
  else if (keys.size > 1 || who.kind === "bank") return [];
  // A short reminder may put the date and the price in two sentences: read it whole, if it names one of each.
  else if (DUE_CUE.test(whole) && !PAST.test(whole)) one = readDueSentence(whole, whole, who, on);
  if (one?.kind !== "due") return [];
  const { sum, ...due } = one;
  // A charge the mail says is owed is part of what must be paid, unless the figure read is already the whole sum.
  const extra = sum ? 0 : chargesIn(text);
  return [{ ...due, amount: Math.round((due.amount + extra) * 100) / 100 }];
}

/** A fund house or lender telling of an instalment already taken: money out, to an investment. */
function readInvestDebit(text: string, who: Sender, on: Day): Bare[] {
  if (FUTURE.test(text) || FAILED.test(text) || !/\b(?:sip|instal(?:l)?ment|investment|purchase)\b/i.test(text))
    return [];
  if (!/\b(?:debited|deducted|paid|collected)\b/i.test(text)) return [];
  const values = [
    ...new Set(
      rupees(text)
        .filter((f) => !MARKETING_BEFORE.test(text.slice(Math.max(0, f.start - 30), f.start)))
        .map((f) => f.value),
    ),
  ];
  if (values.length !== 1) return [];
  const sip = /\bsip\b/i.test(text);
  return [
    {
      kind: "spent",
      amount: values[0] as number,
      where: sip ? `${who.name} SIP` : who.name,
      sort: "invest",
      on: txDay(text, on),
    },
  ];
}

// --- Bookings written as text --------------------------------------------------------------------------------

const FLIGHT_NO = /\b(6E|AI|IX|QP|SG|UK|I5|G8|EK|QR|SQ|EY|LH|BA|TG|MH|AK|FZ|UL|WY)[\s-]?(\d{2,4})\b/g;
const CODE_LABEL = String.raw`(?:PNR|TIN|ticket\s*(?:id|no\.?|number)|e-?ticket\s*(?:no\.?|number)|booking\s*(?:id|ref(?:erence)?|no\.?|number|code)|confirmation\s*(?:no\.?|number|code|#)|reservation\s*(?:id|no\.?|number|code)|itinerary\s*(?:id|no\.?|number)|order\s*id|trip\s*id)`;
// A code may be dotted or dashed ("3345.221.889", "ABH-55120983"), never ending on the dot.
const CODE = new RegExp(
  String.raw`\b${CODE_LABEL}(?:\s*(?:no\.?|number))?\s*(?:is\s+)?[:#-]?\s*([A-Z0-9](?:[A-Z0-9]|[.\-](?=[A-Z0-9])){4,19})(?![A-Z0-9])`,
  "gi",
);
/** The booking's own code: one with a digit, or a run of capitals ("KXYZAB"); never a word ("below"). */
function codeIn(text: string): string | undefined {
  for (const m of text.matchAll(CODE)) {
    const c = m[1] ?? "";
    if (/\d/.test(c) || /^[A-Z]{5,8}$/.test(c)) return c;
  }
  // "Your booking WBKT0098812 for …": a code in capitals and digits right after the word, with no label.
  return /\b(?:booking|reservation|ticket|PNR)\s+(?:#\s*)?([A-Z0-9]*\d[A-Z0-9]*[A-Z][A-Z0-9]*|[A-Z]+[A-Z0-9]*\d[A-Z0-9]*)\b/
    .exec(text)?.[1]
    ?.match(/^.{6,20}$/)?.[0];
}
/** Codes as written may differ in their dots and dashes; compared without them. */
export const sameCode = (a: string, b: string) =>
  a.replace(/[.\-\s]/g, "").toUpperCase() === b.replace(/[.\-\s]/g, "").toUpperCase();

const CANCEL =
  /\b(?:has\s+been|is|was|have\s+been|got)\s+cancel+ed\b|\bcancel+ation\s+(?:is\s+)?(?:confirmed|successful|processed)\b|\bwe\s+(?:have\s+)?cancel+ed\b/i;
const FREE_CANCEL =
  /\bfree\s+cancel+ation\b|\bcancel+ation\s+(?:policy|charges?|fee|until|till|before)\b|\bcancel\s+(?:for\s+free|by|before)\b/gi;
const TOTAL_PAID =
  /\b(?:total\s+(?:amount\s+)?(?:paid|fare|price|charged)|amount\s+paid|grand\s+total|total\s+fare|you\s+paid|total\s+booking\s+amount|total\s+amount|total)\b\s*[:-]?\s*/i;
/** A schedule change, and where its new day is written. */
const MOVED =
  /\bre-?scheduled\b|\brescheduling\b|\bschedule\s+(?:change|changed)\b|\bhas\s+been\s+(?:changed|moved|preponed|postponed|retimed)\b|\bnew\s+(?:departure|date|time|timing|schedule)\b|\brevised\s+(?:departure|schedule|timing|date|time)\b|\b(?:preponed|postponed)\b/i;
const MOVED_TO =
  /\b(?:re-?scheduled\s+(?:to|for)|changed\s+to|moved\s+to|preponed\s+to|postponed\s+to|new\s+(?:departure|date|time|timing|schedule)(?:\s+(?:date|time|is|will\s+be))?|revised\s+(?:departure|schedule|timing|date|time)(?:\s+(?:date|time|is))?|now\s+(?:departs|leaves|on))\b\s*[:\-|]?\s*/gi;
const BOOKED =
  /\b(?:pnr|booking|booked|ticket|tickets|e-?ticket|reservation|itinerary|check[\s-]?in|journey|boarding|you.re\s+going|confirmed|tin)\b/i;
const CONFIRMED =
  /\b(?:booked|booking\s+(?:is\s+)?confirmed|(?:is|are|been)\s+confirmed|you(?:’|')?re\s+going|your\s+(?:tickets?|e-?tickets?|booking|reservation|stay|trip|itinerary)|e-?ticket|check-?in\s*:)/i;
const TIME = /\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b|\b(?:[01]?\d|2[0-3]):[0-5]\d\b/i;

const CITIES = [...new Set(Object.values(AIRPORTS))];
const CITY_ROUTE = new RegExp(
  String.raw`\b(${CITIES.join("|")})\b\s*(?:\([A-Z]{3}\))?\s*(?:→|->|–|-|to|›|>)\s*\b(${CITIES.join("|")})\b`,
);
/** A place as a person says it: an airport code to its city, a city name as it is. */
const place = (s: string) => cityOf(s) || CITIES.find((c) => c.toLowerCase() === s.toLowerCase()) || "";

function paidIn(raw: string): number | undefined {
  // "Total (INR) ₹21,560.00": the currency in brackets is a label, not a figure.
  const text = raw.replace(/\(\s*(?:inr|rs\.?|₹)\s*\)/gi, "");
  const m = TOTAL_PAID.exec(text);
  if (m) {
    const at = (m.index ?? 0) + m[0].length;
    const f = rupees(text.slice(at, at + 30))[0];
    if (f && f.start <= 4) return f.value;
  }
  // "₹1,198 paid"
  for (const f of rupees(text)) if (/^\s*(?:paid|charged)\b/i.test(text.slice(f.end, f.end + 10))) return f.value;
  // "Fare: Rs 1,150", when the mail names one fare and no other ("Base fare" is never the price).
  const fares = new Set<number>();
  for (const m of text.matchAll(/\b(?<!base\s)(?:fare|price|amount)\s*[:-]\s*/gi)) {
    const at = (m.index ?? 0) + m[0].length;
    const f = rupees(text.slice(at, at + 30))[0];
    if (f && f.start <= 4) fares.add(f.value);
  }
  return fares.size === 1 && !/\bbase\s+fare\b/i.test(text) ? [...fares][0] : undefined;
}

/** The name right before an event's date: "Booking ID: BMS887766. Avatar 3, 20 Dec 2026, 7:30 PM" is "Avatar 3". */
function eventName(text: string, on: Day): string | undefined {
  const d = dates(text, on, "future")[0];
  if (!d) return undefined;
  const before = text.slice(0, d.start).replace(/[\s,|–-]*(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?[\s,]*)?$/i, "");
  const name =
    before
      .split(/[.\n|]\s+|\n/)
      .at(-1)
      ?.trim() ?? "";
  return name.length >= 2 && name.length <= 60 && /^[A-Z0-9]/.test(name) && !/[:@]/.test(name) && /[a-z]/i.test(name)
    ? name
    : undefined;
}

/** The day a schedule change moved a booking to, or null when the mail doesn't say clearly. */
function movedTo(text: string, on: Day): Day | null {
  const days = new Set<Day>();
  for (const m of text.matchAll(MOVED_TO)) {
    const end = (m.index ?? 0) + m[0].length;
    const d = dates(text.slice(end, end + 40), on, "future")[0];
    if (d && d.start <= 12 && d.day >= on) days.add(d.day);
  }
  return days.size === 1 ? ([...days][0] as Day) : null;
}

type BookingBare = Extract<Bare, { kind: "booking" }>;
/** "unclear": a booking mail whose day could not be read, so it is listed as unread rather than guessed. */
type BookingRead = BookingBare | "unclear" | null;

function readBookingText(text: string, subject: string, on: Day, who: Sender): BookingRead {
  const all = `${subject}\n${text}`;
  const code = codeIn(all);
  const isCancel =
    /\bcancel+(?:ed|ation)\b/i.test(subject.replace(FREE_CANCEL, "")) ||
    CANCEL.test(text.split("\n").slice(0, 8).join("\n").replace(FREE_CANCEL, ""));
  const moved = !isCancel && MOVED.test(all);
  const newDay = moved ? movedTo(all, on) : null;
  // A schedule change that doesn't say its new day clearly is not guessed.
  if (moved && !newDay && !/\bcheck[\s-]?in\b/i.test(text)) return "unclear";
  const amount = isCancel ? undefined : paidIn(text);
  const extra = {
    ...(code ? { code } : {}),
    ...(amount ? { amount } : {}),
    ...(isCancel ? { cancelled: true } : {}),
    ...(moved ? { moved: true } : {}),
  };
  const asked = (b: BookingBare): BookingBare =>
    code || isCancel ? b : { ...b, doubt: `${who.name}: is this booking yours?` };
  // With no code, only a mail that says it was booked is asked about; "Tickets open on 20 Dec" is not one.
  const said = code || CONFIRMED.test(all);
  const marketing = MARKETING.test(all);

  // A stay: check-in and check-out dates.
  const cin = /\bcheck[\s-]?in(?:\s+date)?\b\s*[:\-|]?\s*(?:[A-Za-z]{3,9},?\s+)?(.{0,30})/i.exec(text);
  const cout = /\bcheck[\s-]?out(?:\s+date)?\b\s*[:\-|]?\s*(?:[A-Za-z]{3,9},?\s+)?(.{0,30})/i.exec(text);
  if (cin && cout) {
    const from = dates(cin[1] ?? "", on, "future")[0]?.day;
    const to = dates(cout[1] ?? "", on, "future")[0]?.day;
    if (from && to && to >= from && (code || (!marketing && said))) {
      // The name is the first capitalised words after "Hotel", "Property" and the like: "Hotel booking confirmed"
      // names no hotel.
      const name =
        [
          ...all.matchAll(
            /\b(?:hotel|property|stay(?:ing)?\s+at|booking\s+at|reservation\s+at|welcome\s+to|(?:confirmed|booked)\s+at)\s*[:-]?\s*([^\n|,.]{3,50})/gi,
          ),
        ]
          .map((m) => (m[1] ?? "").trim())
          .find((n) => /^[A-Z]/.test(n)) ??
        /\bat\s+([A-Z][^\n|,.]{2,50}?)\s+(?:is|has\s+been)\s+(?:confirmed|cancel)/.exec(subject)?.[1];
      const title = name ? `Stay at ${nameCase(name.replace(/\s+(?:is|has been).*$/i, ""))}` : "Stay";
      return asked({ kind: "booking", sort: "stay", title, from, to, ...extra });
    }
  }

  // A flight: flight numbers with dates and airports or cities.
  const legs: { day: Day; from?: string; to?: string }[] = [];
  for (const m of all.matchAll(FLIGHT_NO)) {
    const at = m.index ?? 0;
    const window = all.slice(at, at + 140).split(/\n(?=.*\b(?:6E|AI|IX|QP|SG|UK)[\s-]?\d)/)[0] ?? "";
    const d = dates(window, on, "future")[0] ?? dates(all.slice(Math.max(0, at - 60), at), on, "future").at(-1);
    if (!d) continue;
    const route =
      /\b([A-Z]{3})\b\s*(?:→|->|–|-|to|›|>|\u2192|\u2708)\s*\b([A-Z]{3})\b/.exec(window) ??
      /\(([A-Z]{3})\)[^()\n]{0,40}?\(([A-Z]{3})\)/.exec(window) ??
      CITY_ROUTE.exec(window);
    const a = place(route?.[1] ?? "");
    const b = place(route?.[2] ?? "");
    legs.push({ day: d.day, ...(a && b ? { from: a, to: b } : {}) });
  }
  // A sale can list a flight too; a booking has a code, or is asked about.
  if (legs.length && (code || (!marketing && !isCancel && said))) {
    const uniq = [...new Map(legs.map((l) => [`${l.day}${l.from}${l.to}`, l])).values()].sort((a, b) =>
      a.day < b.day ? -1 : 1,
    );
    if (moved) {
      // A change moves the one flight; a change to one leg of several is not guessed.
      if (uniq.length !== 1 || !newDay) return "unclear";
      uniq[0] = { ...(uniq[0] as (typeof uniq)[number]), day: newDay };
    }
    const firstLeg = uniq[0];
    const lastLeg = uniq.at(-1);
    if (!firstLeg || !lastLeg) return null;
    const home = firstLeg.from;
    const round = uniq.length > 1 && home && lastLeg.to === home;
    const dest = round ? firstLeg.to : lastLeg.to;
    const title = round && dest ? `${dest} and back` : dest ? `Flight to ${dest}` : "Flight";
    return asked({ kind: "booking", sort: "flight", title, from: firstLeg.day, to: lastLeg.day, ...extra });
  }

  // A train: a ten-digit PNR, a journey date and the stations.
  if (/\btrain\b|\birctc\b/i.test(all)) {
    const pnr = /\bPNR\s*(?:no\.?|number)?\s*[:-]?\s*(\d{10})\b/i.exec(all)?.[1];
    const dj = /\b(?:date\s+of\s+journey|journey\s+date|boarding\s+date|departure)\b\s*[:\-|]?\s*(.{0,30})/i.exec(text);
    const day = newDay ?? (dj ? dates(dj[1] ?? "", on, "future")[0]?.day : undefined);
    const to = /\bTo\s*[:\-|]\s*([A-Z][A-Za-z .]{2,40}?)(?:\s*\(|\s*\||\n|$)/.exec(text)?.[1];
    if (day && (pnr || code || (!marketing && said))) {
      const title = to ? `Train to ${nameCase(to.trim())}` : "Train";
      const b: BookingBare = { kind: "booking", sort: "train", title, from: day, to: day, ...extra };
      return pnr ? { ...b, code: pnr } : asked(b);
    }
  }

  // A bus: a journey date and a route.
  if (/\bbus\b/i.test(all) || /bus$/i.test(who.name)) {
    const dj = /\b(?:date\s+of\s+journey|journey\s+date|travel\s+date|departure)\b\s*[:\-|]?\s*(.{0,30})/i.exec(text);
    const day = newDay ?? (dj ? dates(dj[1] ?? "", on, "future")[0]?.day : undefined);
    const route = /\b(?:from\s+)?([A-Z][a-z]+)\s+(?:to|→|->|-)\s+([A-Z][a-z]+)\b/.exec(text);
    if (day && (code || (!marketing && said))) {
      const title = route?.[2] ? `Bus to ${route[2]}` : "Bus";
      return asked({ kind: "booking", sort: "bus", title, from: day, to: day, ...extra });
    }
  }

  // A show, a match, a talk: its day, and its hours when it has a time (three, when the end isn't given).
  if (who.kind === "events" && !isCancel && !marketing && said) {
    const title =
      /\b(?:tickets?|passes?|booking|seats?)\s+(?:for|to)\s+(.{3,60}?)\s*$/i.exec(subject)?.[1] ??
      /\b(?:going\s+to|tickets?\s+for|booked\s+for)\s+(.{3,60}?)(?=\s+on\s|\s*[,|\n]|$)/i.exec(text)?.[1] ??
      text
        .split("\n")
        .map((l) => l.trim())
        .find((l) => l.length >= 3 && l.length <= 60 && !/[:\d]/.test(l)) ??
      eventName(text, on);
    const d = dates(text, on, "future").find((x) => x.day >= on);
    if (title && d) {
      const around = text.slice(Math.max(0, d.start - 20), d.end + 25);
      return asked({
        kind: "booking",
        sort: "event",
        title: nameCase(title.replace(/[\s\-–|.,;:!]+$/, "")),
        from: d.day,
        to: d.day,
        ...(TIME.test(around) ? { hours: 3 } : {}),
        ...extra,
      });
    }
  }

  // A cancellation that names its code cancels the booking with that code, whatever its dates.
  if (isCancel && code) return { kind: "booking", title: "Booking", from: on, to: on, ...extra };
  return null;
}

// --- The letter ----------------------------------------------------------------------------------------------
const READS: Record<string, ("alert" | "bill" | "due" | "booking" | "invest")[]> = {
  bank: ["bill", "alert", "due"],
  card: ["bill", "alert"],
  travel: ["booking"],
  events: ["booking"],
  bills: ["due"],
  invest: ["due", "invest"],
  lender: ["due"],
  insurance: ["due"],
};

const BOOKS = new Set<string>(["travel", "events"]);
const BILLS = new Set<string>(["bank", "card", "bills", "invest", "lender", "insurance"]);

/** Words that make a mail from a money sender a money mail. */
const MONEY_WORD =
  /\b(?:disburs\w*|debit(?:ed)?|credit(?:ed)?|spent|withdrawn|bal(?:ance)?|due|bill|emi|premium|sip|payment|paid|charged|refund|revers\w*|statement|transaction|txn|amount|instal(?:l)?ment|renew\w*|subscription)\b/i;
/** Mails understood to say nothing for the weeks: they are not misses. */
const SAYS_NOTHING = [
  MARKETING,
  /\b\d+\s*%\s+(?:off|cashback|discount)\b|\bcashback\b[^.\n]{0,40}\bup\s*to\b|\bvalid\s+(?:till|until|up\s*to)\b/i,
  EMI_CONVERT,
  /\b(?:credit\s+|card\s+)?limit\b[^.\n]{0,50}\b(?:increas|enhanc|revis|chang|reduc|upgrad)/i,
  /\b(?:due|payable|outstanding)\b[^.\n]{0,40}\bcr\b|\bno\s+payment\s+(?:is\s+)?(?:due|required)\b|\bnothing\s+to\s+pay\b/i,
  /\btotal\s+(?:amount\s+|amt\.?\s+)?(?:due|payable|outstanding)\s*[:-]?\s*(?:rs\.?|inr|₹)?\s*0(?:\.0{1,2})?(?![\d,]|\.\d)/i,
];
/** A biller, lender, insurer or fund house saying a payment went through: the bank tells the money, not them. */
const PAID_NOTE =
  /\bsuccessful(?:ly)?\b|\breceived\s+(?:your\s+)?payment\b|\bpayment\s+(?:of\s+.{0,20})?(?:is\s+|has\s+been\s+)?(?:received|confirmed)\b|\bthank\s+you\s+for\s+(?:your\s+)?payment\b|\bhas\s+been\s+paid\b|\breceipt\b/i;

/** What a mail with nothing read would have been about, or null when it isn't the kind that must be read. */
function aboutOf(text: string, subject: string, who: Sender, on: Day): Unread["about"] | null {
  if (!who.kind) return null;
  const all = `${subject}\n${text}`;
  if (BOOKS.has(who.kind)) return BOOKED.test(all) && dates(text, on, "future").length ? "booking" : null;
  if (!BILLS.has(who.kind)) return null;
  const figs = figures(text);
  return figs.some((f) => !f.bare || f.foreign) && MONEY_WORD.test(all) ? "money" : null;
}

function saysNothing(text: string, who: Sender): boolean {
  if (SAYS_NOTHING.some((re) => re.test(text))) return true;
  if (PRICE_NOTICE.test(text) && !CHARGED_ON.test(text.replace(PRICE_NOTICE, ""))) return true;
  // A failed payment that moved nothing, or money promised back that isn't back yet.
  if (FAILED.test(text) || WILL_COME_BACK.test(text)) return true;
  return who.kind !== "bank" && who.kind !== "card" && PAID_NOTE.test(text);
}

interface Read {
  facts: Fact[];
  unread: Unread | null;
}

function read(letter: Letter): Read {
  let who = whoSent(letter.from, letter.signedBy);
  const raw = words(letter);
  const fwd = forwarded(normalize(letter.subject), raw);
  let text = raw;
  if (fwd) {
    who = senderOf(domainOf(fwd.from));
    text = fwd.text;
  }
  if (isOtp(text) || who.promo) return { facts: [], unread: null };
  const clean = body(text);
  const subject = normalize(letter.subject);
  const facts: Bare[] = [];
  let unclear = false;

  const marked = letter.html ? readMarkup(letter.html, letter.on, who.name) : [];
  for (const m of marked) facts.push(m as Bare);
  const reads = READS[who.kind ?? ""] ?? [];
  if (!marked.some((m) => m.kind === "booking") && reads.includes("booking")) {
    const b = readBookingText(clean, subject, letter.on, who);
    if (b === "unclear") unclear = true;
    else if (b) facts.push(b);
  }
  if (reads.includes("bill")) {
    const bill = readCardBill(clean, subject, who, letter.on);
    if (bill) facts.push(...bill);
    else if (reads.includes("alert")) facts.push(...readAlert(clean, who, letter.on));
    if (!bill && reads.includes("due") && !facts.some((f) => f.kind === "spent" || f.kind === "income"))
      facts.push(...readDue(clean, who, letter.on));
  } else if (reads.includes("due") && !marked.some((m) => m.kind === "due"))
    facts.push(...readDue(clean, who, letter.on));
  if (reads.includes("invest") && !facts.length) facts.push(...readInvestDebit(clean, who, letter.on));

  const trip = joinLegs(facts as Leg[]);
  const out = trip.flatMap(({ origin: _o, dest: _d, ...f }, i): Fact[] => {
    const base = { ref: `${letter.id}#${i}`, on: f.on ?? letter.on, source: who.name };
    if (fwd) {
      // A forwarded mail's money is someone's older news; its bookings and bills may not be the person's own.
      if (f.kind === "balance" || f.kind === "spent" || f.kind === "income" || f.kind === "paid") return [];
      return [
        {
          ...f,
          ...base,
          doubt: f.kind === "booking" ? "Forwarded to you: is this yours?" : "Forwarded to you: is this yours to pay?",
        } as Fact,
      ];
    }
    if (!who.kind)
      return [{ ...f, ...base, doubt: `I don’t know ${who.domain || "this sender"}: is this yours?` } as Fact];
    // Markup is read from anyone; a booking or a bill from a sender that doesn't usually send one is asked about.
    const usual = f.kind === "booking" ? BOOKS.has(who.kind) : f.kind === "due" ? BILLS.has(who.kind) : true;
    if (!usual) return [{ ...f, ...base, doubt: `${who.name} doesn’t usually send this: is it yours?` } as Fact];
    return [{ ...f, ...base } as Fact];
  });
  // A forwarded mail is someone else's news: not a miss of the person's own.
  if (out.length || fwd) return { facts: out, unread: null };
  const about = unclear ? "booking" : aboutOf(clean, subject, who, letter.on);
  if (!about || (!unclear && saysNothing(`${subject}\n${clean}`, who))) return { facts: out, unread: null };
  return { facts: out, unread: { from: who.name, on: letter.on, about } };
}

/** Everything one mail states, as facts. An OTP, a promotion or an unclear mail states nothing. */
export function readLetter(letter: Letter): Fact[] {
  return read(letter).facts;
}

/**
 * A batch of mails: their facts, and the mails that looked like money or a booking from a sender who sends those
 * but could not be read. Those carry who, when and what about, never the mail's words, so a screen can say
 * "3 I couldn’t read" and list them. Pass `unread` to `toItems` so it reaches the screen with the rest.
 */
export function readMail(letters: Letter[]): { facts: Fact[]; unread: Unread[] } {
  const facts: Fact[] = [];
  const unread: Unread[] = [];
  for (const l of letters) {
    const r = read(l);
    facts.push(...r.facts);
    if (r.unread) unread.push(r.unread);
  }
  return { facts, unread };
}

type Leg = Bare & { origin?: string; dest?: string };

/** Legs of one booking (same code) become one trip from the first day to the last. Ending where it began: "X and back". */
function joinLegs(facts: Leg[]): Leg[] {
  const out: Leg[] = [];
  const byCode = new Map<string, (BookingBare & { origin?: string; dest?: string })[]>();
  for (const f of facts) {
    if (f.kind === "booking" && f.code && (f.sort === "flight" || f.sort === "train" || f.sort === "bus")) {
      byCode.set(f.code, [...(byCode.get(f.code) ?? []), f]);
    } else out.push(f);
  }
  for (const legs of byCode.values()) {
    const sorted = [...legs].sort((a, b) => (a.from < b.from ? -1 : 1));
    const firstLeg = sorted[0] as (typeof legs)[number];
    const lastLeg = sorted.at(-1) as (typeof legs)[number];
    if (sorted.length === 1) {
      out.push(firstLeg);
      continue;
    }
    const round = firstLeg.origin && lastLeg.dest && firstLeg.origin === lastLeg.dest;
    const title = round && firstLeg.dest ? `${firstLeg.dest} and back` : lastLeg.title;
    const amount = sorted.find((l) => l.amount)?.amount;
    out.push({
      ...firstLeg,
      title,
      to: lastLeg.to,
      ...(amount ? { amount } : {}),
      ...(sorted.every((l) => l.cancelled) ? { cancelled: true } : {}),
    });
  }
  return out;
}
