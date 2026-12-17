// One mail to the facts it states. Code decides, never a model: a figure counts only when the bank's own words
// point at it, and a mail that is unclear says nothing rather than something wrong.
import type { Day } from "days";
import { htmlToText } from "./html.ts";
import { type Figure, rupees } from "./money.ts";
import { cityOf } from "./places.ts";
import { readMarkup } from "./schema.ts";
import { type Sender, senderOf, whoSent } from "./senders.ts";
import { body, domainOf, forwarded, isOtp, nameCase, normalize, payeeWords, sentences } from "./text.ts";
import type { Fact, Letter } from "./types.ts";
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
interface Account {
  last: string;
  card: boolean;
  credit: boolean;
  debitCard?: boolean;
}
/** The account an alert is about: the first one it names, and whether that is a card, by the words right before it. */
function accountIn(text: string, who: Sender): Account | null {
  for (const m of text.matchAll(ACCT)) {
    const at = m.index ?? 0;
    const before = text.slice(Math.max(0, at - 25), at + (m[1] ? m[1].length : 0)).toLowerCase();
    const word = (m[1] ?? "").toLowerCase();
    const isCard = word === "card" || (!m[1] && /\bcard\b[^.\n]{0,12}$/.test(before));
    const isAccount = word !== "" && word !== "card";
    const debitCard = isCard && /debit\s*card/.test(before);
    const credit =
      isCard && !debitCard && (who.kind === "card" || /credit\s*card/.test(before) || !/debit/.test(before));
    if (!isCard && !isAccount && !/\b(?:a\/?c|acct|account)\b[^.\n]{0,12}$/.test(before)) continue;
    return { last: (m[2] ?? m[3] ?? "").slice(-4), card: isCard, credit, ...(debitCard ? { debitCard } : {}) };
  }
  // "your HDFC Bank Credit Card" with no digits still names one card.
  if (who.kind === "card" || /\byour\b[^.\n]{0,30}\bcredit\s*card\b/i.test(text))
    return { last: "", card: true, credit: true };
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
          /\bto\s+(?:VPA\s+)?(.{2,80}?)(?=\s+on\s|\.\s|\.$|\s+ref|\s+avl|\s+UPI|\n|$)/i,
          /\bmerchant(?:\s+name)?(?:\s*[:\-|]){1,2}\s*(.{2,60}?)(?=\s*\||\.\s|\.$|,|\n|$)/i,
          /\b(?:info|remarks?)\s*[:-]\s*(.{2,80}?)(?=\.\s|\n|$)/i,
          /\btowards\s+(.{2,60}?)(?=\s+on\s|\.\s|\.$|,|\n|$)/i,
        ]
      : [
          /\b(?:from|by)\s+(?:VPA\s+)?(?!(?:NEFT|IMPS|RTGS|UPI)\b)(.{2,80}?)(?=\s+on\s|\.\s|\.$|\s+ref|\s+avl|\n|$)/i,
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
    .replace(/[\s,;:.\-/|]+$/, "")
    .trim();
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
const NOT_BALANCE_BEFORE =
  /\b(?:wallet|fas\s?tag|tag|paytm|amazon\s*pay|points?|rewards?|loan|outstanding|limit|credit|card|coins?|gift)\b[^.\n]{0,25}$/i;
const LIMIT_BEFORE = /\b(?:limit|lmt|outstanding|total\s+due|min(?:imum)?\.?\s+(?:amount\s+)?due)\b[^.\n]{0,20}$/i;
const FAILED =
  /\b(?:failed|declined|unsuccessful|could\s+not\s+be\s+(?:processed|completed)|was\s+not\s+successful|has\s+been\s+rejected)\b/i;
const FUTURE =
  /\b(?:will|shall|’ll|'ll)\s+be\s+(?:debited|credited|charged|deducted|presented|auto[\s-]?debited)\b|\b(?:is|are)\s+scheduled\b|\bupcoming\b|\breminder\b|\bis\s+due\b/i;
const BAL_WORD =
  /\b(?:avl\.?\s*bal(?:ance)?|avbl\.?\s*bal(?:ance)?|available\s+bal(?:ance)?|a\/c\s+bal(?:ance)?|account\s+bal(?:ance)?|closing\s+bal(?:ance)?|clear\s+bal(?:ance)?|bal(?:ance)?)\b/gi;

function txDay(text: string, on: Day): Day {
  const near = dates(text, on, "past").find((d) => within(d.day, addDays(on, -10), addDays(on, 1)));
  return near?.day ?? on;
}

/** A bank or card alert: one payment in or out, and the balance it states. */
function readAlert(text: string, who: Sender, on: Day): Bare[] {
  // A failed payment moved nothing, and one still to come has not moved yet: that is a due, read elsewhere.
  if (FAILED.test(text) || FUTURE.test(text)) return [];
  const acct = accountIn(text, who);
  if (!acct) return [];
  const spans = senderSpans(text);
  const figs = rupees(text).filter((f) => {
    const before = text.slice(Math.max(0, f.start - 30), f.start);
    return !MARKETING_BEFORE.test(before) && !LIMIT_BEFORE.test(before) && f.side !== "dr";
  });
  const out: Bare[] = [];

  // The balance: a balance word pointing at a figure, on a bank account, not a wallet, tag, limit or loan.
  const balances = new Set<Figure>();
  if (who.kind === "bank" && !acct.card) {
    for (const m of text.matchAll(BAL_WORD)) {
      const at = m.index ?? 0;
      if (inside(at, spans)) continue;
      if (NOT_BALANCE_BEFORE.test(text.slice(Math.max(0, at - 30), at + m[0].length))) continue;
      const after = figs.filter((f) => f.start >= at);
      const n = nearest(after, at, at + m[0].length, 40) ?? nearest(figs, at, at + m[0].length, 15);
      if (n) balances.add(n.fig);
    }
  }
  const bal = [...new Set([...balances].map((f) => f.value))];
  if (bal.length === 1 && !FASTAG.test(text)) {
    const fig = [...balances][0] as Figure;
    const asOf = /as\s+(?:of|on)\s+(?:yesterday,?\s+)?(.{4,20})/i.exec(
      text.slice(Math.max(0, fig.start - 80), fig.end + 40),
    );
    const day = asOf ? dates(asOf[1] ?? "", on, "past")[0]?.day : undefined;
    const balDay = day && within(day, addDays(on, -7), on) ? day : on;
    out.push({ kind: "balance", account: label(who, acct), amount: fig.value, on: balDay });
  }

  // The payment: every verb that points at a figure, with balance figures set aside.
  const all = anchors(text, figs, spans).filter((a) => !balances.has(a.fig));
  let tx = all.filter((a) => a.dir !== "neutral");
  // A card alert that only says "Transaction Amount" is a charge: cards move one way unless they say otherwise.
  if (!tx.length && acct.credit) tx = all;
  const values = [...new Set(tx.map((a) => a.fig.value))];
  if (values.length !== 1) return out;
  const value = values[0] as number;
  const mine = tx.filter((a) => a.fig.value === value).sort((a, b) => a.gap - b.gap);
  const dir = mine[0]?.dir ?? "neutral";
  const day = txDay(text, on);
  const back = mine.some((a) => a.dir === "back") || /\b(?:refund|revers(?:ed|al)|chargeback)\b/i.test(text);
  if (FASTAG.test(text) && !/recharg|top[\s-]?up/i.test(text)) return out; // a toll comes out of the tag, not the bank

  if (back && dir !== "debit") {
    const where = counterpart(text, "in") || counterpart(text, "out") || "Refund";
    out.push({ kind: "spent", amount: -value, where, account: label(who, acct), on: day });
    return out;
  }
  if (dir === "credit") {
    if (acct.credit) {
      // Money into a credit card is a bill paid, never income.
      if (/\bpayment\b/i.test(text))
        out.push({ kind: "paid", what: `${who.name} card bill`, amount: value, account: label(who, acct), on: day });
      return out;
    }
    const from = counterpart(text, "in");
    const salary = /\b(?:sal(?:ary)?|payroll)\b/i.test(text);
    const sort = SELF.test(from) || SELF.test(text);
    if (sort) return out; // money from the person's own other account is not income
    out.push({
      kind: "income",
      amount: value,
      from: from || (salary ? "Salary" : "Money in"),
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
    where: where || (FASTAG.test(text) ? "FASTag recharge" : "Payment"),
    account: label(who, acct),
    ...(sort ? { sort } : {}),
    on: day,
  });
  return out;
}

// --- Card bills ----------------------------------------------------------------------------------------------
const TOTAL_LABEL =
  /\b(?:total\s+(?:amount\s+|amt\.?\s+)?(?:due|payable|outstanding)|total\s+outstanding|statement\s+balance|amount\s+payable|total\s+dues)\b/gi;
const MIN_LABEL = /\bmin(?:imum)?\.?\s+(?:amount\s+|amt\.?\s+)?(?:due|payable)\b/gi;
const BILL_WORDS =
  /\b(?:total\s+(?:amount\s+|amt\.?\s+)?(?:due|payable|outstanding)|min(?:imum)?\.?\s+(?:amount\s+|amt\.?\s+)?(?:due|payable)|statement\s+balance)\b/i;
const DUE_LABEL =
  /\b(?:(?:payment\s+)?due\s+(?:date|by|on)|pay(?:ment)?\s+by|last\s+date(?:\s+(?:for|of)\s+payment)?)\b/gi;

/** A card statement: the total due and its date. The minimum due is never the bill. Null: not a card bill. */
function readCardBill(text: string, subject: string, who: Sender, on: Day): Bare[] | null {
  const all = `${subject}\n${text}`;
  const isCard = who.kind === "card" || /credit\s*card/i.test(all) || (/\bcard\b/i.test(all) && /statement/i.test(all));
  // Any total or minimum due marks a bill: such a mail is read as a bill or not at all, never as a payment.
  if (!isCard || !BILL_WORDS.test(text)) return null;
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
  const card = label(who, { ...acct, card: true, credit: true });
  return [{ kind: "due", what: `${card} bill`, amount, due, account: card }];
}

// --- Bills, EMIs, SIPs, premiums and renewals still to come --------------------------------------------------
const DUE_CUE =
  /\b(?:emi|instal(?:l)?ment|premium|sip|subscription|membership|renew(?:al|s|ed)?|auto[\s-]?(?:debit|pay)|bill|due|mandate|(?:will|’ll|'ll)\s+be\s+(?:debited|charged|deducted|presented))\b/i;
const PAST =
  /\b(?:has\s+been|was|have\s+been)\s+(?:debited|paid|charged|received|deducted|processed)\b|\bsuccessful(?:ly)?\b|\bthank\s+you\s+for\s+(?:your\s+)?payment\b/i;

function readDueSentence(s: string, who: Sender, on: Day): Bare | null {
  const figs = rupees(s).filter((f) => {
    const before = s.slice(Math.max(0, f.start - 30), f.start);
    return (
      !/\b(?:late|penalty|fee|charges?|minimum|min\.?)\b[^.]{0,20}$/i.test(before) && !MARKETING_BEFORE.test(before)
    );
  });
  const values = [...new Set(figs.map((f) => f.value))];
  const days = [...new Set(dates(s, on, "future").map((d) => d.day))].filter((d) => d >= on && d <= addDays(on, 120));
  if (values.length !== 1 || days.length !== 1) return null;
  const what = /\bemi\b|instal(?:l)?ment/i.test(s)
    ? `${who.name} EMI`
    : /\bsip\b/i.test(s)
      ? `${who.name} SIP`
      : /\bpremium\b/i.test(s)
        ? `${who.name} premium`
        : /subscription|membership|renew|plan\b/i.test(s)
          ? who.name
          : `${who.name} bill`;
  return { kind: "due", what, amount: values[0] as number, due: days[0] as Day };
}

function readDue(text: string, who: Sender, on: Day): Bare[] {
  const found: Bare[] = [];
  for (const s of sentences(text)) {
    if (!DUE_CUE.test(s) || PAST.test(s)) continue;
    const one = readDueSentence(s, who, on);
    if (one) found.push(one);
  }
  // The same due told twice in one mail is one due; two different ones means it is unclear.
  const keys = new Set(found.map((f) => JSON.stringify(f)));
  if (keys.size === 1) return [found[0] as Bare];
  if (keys.size > 1 || who.kind === "bank") return [];
  // A short reminder may put the date and the price in two sentences: read it whole, if it names one of each.
  const whole = text.replace(/\n/g, " ");
  if (!DUE_CUE.test(whole) || PAST.test(whole)) return [];
  const one = readDueSentence(whole, who, on);
  return one ? [one] : [];
}

// --- Bookings written as text --------------------------------------------------------------------------------

const FLIGHT_NO = /\b(6E|AI|IX|QP|SG|UK|I5|G8|EK|QR|SQ|EY|LH|BA|TG|MH|AK|FZ|UL|WY)[\s-]?(\d{2,4})\b/g;
const CODE =
  /\b(?:PNR|ticket\s*(?:id|no\.?|number)|booking\s*(?:id|ref(?:erence)?|no\.?|number|code)|confirmation\s*(?:no\.?|number|code)|reservation\s*(?:id|no\.?|number|code)|itinerary\s*(?:id|no\.?|number)|order\s*id|trip\s*id)\s*(?:no\.?|number)?\s*[:#-]?\s*([A-Z0-9][A-Z0-9-]{4,15})\b/i;
const CANCEL =
  /\b(?:has\s+been|is|was|have\s+been|got)\s+cancel+ed\b|\bcancel+ation\s+(?:is\s+)?(?:confirmed|successful|processed)\b|\bwe\s+(?:have\s+)?cancel+ed\b/i;
const FREE_CANCEL =
  /\bfree\s+cancel+ation\b|\bcancel+ation\s+(?:policy|charges?|fee|until|till|before)\b|\bcancel\s+(?:for\s+free|by|before)\b/gi;
const TOTAL_PAID =
  /\b(?:total\s+(?:amount\s+)?(?:paid|fare|price|charged)|amount\s+paid|grand\s+total|total\s+fare|you\s+paid|total\s+booking\s+amount|total)\b\s*[:-]?\s*/i;

function paidIn(text: string): number | undefined {
  const m = TOTAL_PAID.exec(text);
  if (!m) return undefined;
  const at = (m.index ?? 0) + m[0].length;
  const f = rupees(text.slice(at, at + 30))[0];
  return f && f.start <= 4 ? f.value : undefined;
}

type BookingBare = Extract<Bare, { kind: "booking" }>;

function readBookingText(text: string, subject: string, on: Day, who: Sender): BookingBare | null {
  const all = `${subject}\n${text}`;
  const code = CODE.exec(all)?.[1];
  const isCancel =
    /\bcancel+(?:ed|ation)\b/i.test(subject.replace(FREE_CANCEL, "")) ||
    CANCEL.test(text.split("\n").slice(0, 8).join("\n").replace(FREE_CANCEL, ""));
  const amount = isCancel ? undefined : paidIn(text);
  const extra = { ...(code ? { code } : {}), ...(amount ? { amount } : {}), ...(isCancel ? { cancelled: true } : {}) };

  // A stay: check-in and check-out dates.
  const cin = /\bcheck[\s-]?in(?:\s+date)?\b\s*[:\-|]?\s*(?:[A-Za-z]{3,9},?\s+)?(.{0,30})/i.exec(text);
  const cout = /\bcheck[\s-]?out(?:\s+date)?\b\s*[:\-|]?\s*(?:[A-Za-z]{3,9},?\s+)?(.{0,30})/i.exec(text);
  if (cin && cout) {
    const from = dates(cin[1] ?? "", on, "future")[0]?.day;
    const to = dates(cout[1] ?? "", on, "future")[0]?.day;
    if (from && to && to >= from && code) {
      const name =
        /\b(?:hotel|property|stay(?:ing)?\s+at|booking\s+at|reservation\s+at|welcome\s+to)\s*[:-]?\s*([A-Z][^\n|,.]{2,50})/i
          .exec(all)?.[1]
          ?.trim() ?? /\bat\s+([A-Z][^\n|,.]{2,50}?)\s+(?:is|has\s+been)\s+(?:confirmed|cancel)/i.exec(subject)?.[1];
      const title = name ? `Stay at ${nameCase(name.replace(/\s+(?:is|has been).*$/i, ""))}` : "Stay";
      return { kind: "booking", sort: "stay", title, from, to, ...extra };
    }
  }

  // A flight: flight numbers with dates and airport codes.
  const legs: { day: Day; from?: string; to?: string }[] = [];
  for (const m of all.matchAll(FLIGHT_NO)) {
    const at = m.index ?? 0;
    const window = all.slice(at, at + 140).split(/\n(?=.*\b(?:6E|AI|IX|QP|SG|UK)[\s-]?\d)/)[0] ?? "";
    const d = dates(window, on, "future")[0] ?? dates(all.slice(Math.max(0, at - 60), at), on, "future").at(-1);
    if (!d) continue;
    const route =
      /\b([A-Z]{3})\b\s*(?:→|->|–|-|to|›|>|\u2192|\u2708)\s*\b([A-Z]{3})\b/.exec(window) ??
      /\(([A-Z]{3})\)[^()\n]{0,40}?\(([A-Z]{3})\)/.exec(window);
    legs.push({ day: d.day, ...(route?.[1] ? { from: route[1], to: route[2] } : {}) });
  }
  // A sale can list a flight too; a booking has a code.
  if (legs.length && code) {
    const uniq = [...new Map(legs.map((l) => [`${l.day}${l.from}${l.to}`, l])).values()].sort((a, b) =>
      a.day < b.day ? -1 : 1,
    );
    const firstLeg = uniq[0];
    const lastLeg = uniq.at(-1);
    if (!firstLeg || !lastLeg) return null;
    const out = cityOf(firstLeg.to ?? "");
    const home = firstLeg.from;
    const round = uniq.length > 1 && home && lastLeg.to === home;
    const dest = round ? out : cityOf(lastLeg.to ?? "");
    const title = round && dest ? `${dest} and back` : dest ? `Flight to ${dest}` : "Flight";
    return { kind: "booking", sort: "flight", title, from: firstLeg.day, to: lastLeg.day, ...extra };
  }

  // A train: a ten-digit PNR, a journey date and the stations.
  if (/\btrain\b|\birctc\b/i.test(all)) {
    const pnr = /\bPNR\s*(?:no\.?|number)?\s*[:-]?\s*(\d{10})\b/i.exec(all)?.[1];
    const dj = /\b(?:date\s+of\s+journey|journey\s+date|boarding\s+date|departure)\b\s*[:\-|]?\s*(.{0,30})/i.exec(text);
    const day = dj ? dates(dj[1] ?? "", on, "future")[0]?.day : undefined;
    const to = /\bTo\s*[:\-|]\s*([A-Z][A-Za-z .]{2,40}?)(?:\s*\(|\s*\||\n|$)/.exec(text)?.[1];
    if (day && (pnr || code)) {
      const title = to ? `Train to ${nameCase(to.trim())}` : "Train";
      return { kind: "booking", sort: "train", title, from: day, to: day, ...extra, ...(pnr ? { code: pnr } : {}) };
    }
  }

  // A bus: a journey date and a route.
  if (/\bbus\b/i.test(all) || /bus$/i.test(who.name)) {
    const dj = /\b(?:date\s+of\s+journey|journey\s+date|travel\s+date|departure)\b\s*[:\-|]?\s*(.{0,30})/i.exec(text);
    const day = dj ? dates(dj[1] ?? "", on, "future")[0]?.day : undefined;
    const route = /\b(?:from\s+)?([A-Z][a-z]+)\s+(?:to|→|->|-)\s+([A-Z][a-z]+)\b/.exec(text);
    if (day && code) {
      const title = route?.[2] ? `Bus to ${route[2]}` : "Bus";
      return { kind: "booking", sort: "bus", title, from: day, to: day, ...extra };
    }
  }

  // A cancellation that names its code cancels the booking with that code, whatever its dates.
  if (isCancel && code) return { kind: "booking", title: "Booking", from: on, to: on, ...extra };
  return null;
}

// --- The letter ----------------------------------------------------------------------------------------------
const READS: Record<string, ("alert" | "bill" | "due" | "booking")[]> = {
  bank: ["bill", "alert", "due"],
  card: ["bill", "alert"],
  travel: ["booking"],
  events: ["booking"],
  bills: ["due"],
  invest: ["due"],
  lender: ["due"],
  insurance: ["due"],
};

const BOOKS = new Set<string>(["travel", "events"]);
const BILLS = new Set<string>(["bank", "card", "bills", "invest", "lender", "insurance"]);

/** Everything one mail states, as facts. An OTP, a promotion or an unclear mail states nothing. */
export function readLetter(letter: Letter): Fact[] {
  let who = whoSent(letter.from, letter.signedBy);
  const raw = words(letter);
  const fwd = forwarded(normalize(letter.subject), raw);
  let text = raw;
  if (fwd) {
    who = senderOf(domainOf(fwd.from));
    text = fwd.text;
  }
  if (isOtp(text) || who.promo) return [];
  const clean = body(text);
  const subject = normalize(letter.subject);
  const facts: Bare[] = [];

  const marked = letter.html ? readMarkup(letter.html, letter.on, who.name) : [];
  for (const m of marked) facts.push(m as Bare);
  const reads = READS[who.kind ?? ""] ?? [];
  if (!marked.some((m) => m.kind === "booking") && reads.includes("booking")) {
    const b = readBookingText(clean, subject, letter.on, who);
    if (b) facts.push(b);
  }
  if (reads.includes("bill")) {
    const bill = readCardBill(clean, subject, who, letter.on);
    if (bill) facts.push(...bill);
    else if (reads.includes("alert")) facts.push(...readAlert(clean, who, letter.on));
    if (!bill && reads.includes("due") && !facts.some((f) => f.kind === "spent" || f.kind === "income"))
      facts.push(...readDue(clean, who, letter.on));
  } else if (reads.includes("due") && !marked.some((m) => m.kind === "due"))
    facts.push(...readDue(clean, who, letter.on));

  const trip = joinLegs(facts as Leg[]);
  return trip.flatMap(({ origin: _o, dest: _d, ...f }, i): Fact[] => {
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
