// What goes to Claude and what may come back. The same checks run on the server and again on the device.
import { type Day, type Item, iso, num, type Rule } from "days";
import { type HiddenValue, leaks, PLACEHOLDER, unmask } from "masking";
import type { Proposed, ReadContext, Reading, ReadReply, ReadRequest, WireItem } from "./types.ts";

export const MODEL = "claude-haiku-5-5";
/** The longest sentence that may leave, in bytes. */
export const MAX_TEXT = 2048;
export const MAX_WANTS = 40;
const MAX_ITEMS = 10;

export const SYSTEM = `You turn one sentence into items for a planner. The sentence is what a person typed about their coming weeks: a plan, a want, a rhythm, a payment, or money they have.

Privacy: on the person's device, names, places, amounts and private numbers were replaced with tokens in double square brackets, such as [[NAME1]], [[PLACE1]], [[AMT1]], [[NUM1]] or [[HIDDEN1]]. Copy a token exactly, character for character, wherever its value belongs. Never guess what a token stands for, never invent a token, and never write a figure, name, phone number or account yourself.

Input is JSON: "today" (YYYY-MM-DD, the person's own date), "weekday" (today's weekday), "text" (the sentence), and "wants" (things the person already wants, each with an "id" and a "title").

Return one item per thing the sentence says. For each item:
- title: a few of the person's own words, with tokens where names and places belong, such as "[[PLACE1]] with [[NAME1]]". No dates or amounts in a title. A clock time may follow a comma: "Dentist, 4pm".
- span: whole days, {from, to}. to is null for one day. "15-17 jan" is from the 15th to the 17th. A trip given one day stays one day. "weekend" means Saturday and Sunday.
- weekly: a rhythm. days is seven characters, Monday first, letters MTWTFSS with "-" for days off: every Saturday is "-----S-", weekdays "MTWTF--". For a number of times a week with no fixed day ("gym 3x a week"), days is null and times is that number. from is when it starts (null for today), until when it stops (null if not said).
- monthly: a day of the month. "Rent on the 1st" is day 1. "The last day of the month" is 31. from as for weekly.
- Set at most one of span, weekly and monthly.
- Dates are relative to today. A day and month with no year is the next one on or after today. 12/01 is the 12th of January: day first. A weekday alone ("tuesday") is the next one after today. "This weekend" is the coming Saturday and Sunday. "Next weekend" is the Saturday and Sunday of next week, weeks running Monday to Sunday.
- Never invent a date. When the time is vague ("mid-January", "soon", "sometime", "in March", "next month"), leave span, weekly and monthly null and set vague true. When no time is given at all, leave them null with vague false.
- hours: how long it takes on its day, when the sentence says so or it is well known: a run 1, a long run 2.5, gym 1, a dentist 1, dinner 2. null means it takes whole days: trips, weddings, races, festivals, moving house. 0 for a payment, a bill, a salary, a purchase or a balance. If it is neither said, well known nor a whole-day thing, use your best plain estimate.
- flexible: true when it could happen on another day of the same week (exercise, practice, study). false for anything tied to its day.
- settled: false while still being weighed ("maybe", "thinking of", "should I", "what if", or a question). true for a statement of fact.
- of: when the item serves one of the wants (long runs before a race, shop hours for a shop), that want's id. When it serves another item in this reply, "new:N", where N is that item's position, counting from 0. Otherwise null.
- amount: the [[AMTn]] token that belongs to this item, or null. direction: "out" for spending, bills, rent, purchases and trips; "in" for salary, income and refunds; null when there is no amount.
- have: true only for money the person has now ("I have [[AMT1]] in the bank"): direction "in", span today, hours 0.
- everyday: true only for usual spending per week ("I spend [[AMT1]] a week"): direction "out", no span, weekly or monthly.

If the sentence holds nothing to turn into an item, return {"items": []}.`;

const nullable = (schema: object) => ({ anyOf: [schema, { type: "null" }] });
const date = { type: "string", format: "date" };
const object = (properties: Record<string, object>) => ({
  type: "object",
  additionalProperties: false,
  required: Object.keys(properties),
  properties,
});

/** The JSON schema Claude's answer must follow (structured outputs). */
export const REPLY_SCHEMA = object({
  items: {
    type: "array",
    items: object({
      title: { type: "string" },
      of: nullable({ type: "string" }),
      span: nullable(object({ from: date, to: nullable(date) })),
      weekly: nullable(
        object({
          days: nullable({ type: "string" }),
          times: nullable({ type: "integer" }),
          from: nullable(date),
          until: nullable(date),
        }),
      ),
      monthly: nullable(object({ day: { type: "integer" }, from: nullable(date) })),
      vague: { type: "boolean" },
      hours: nullable({ type: "number" }),
      flexible: { type: "boolean" },
      settled: { type: "boolean" },
      amount: nullable({ type: "string" }),
      direction: nullable({ type: "string", enum: ["in", "out"] }),
      have: { type: "boolean" },
      everyday: { type: "boolean" },
    }),
  },
});

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
/** The user turn: the masked request without its code. */
export function userTurn(req: Omit<ReadRequest, "code">): string {
  const weekday = WEEKDAYS[(new Date(`${req.today}T00:00Z`).getUTCDay() + 6) % 7];
  return JSON.stringify({ today: req.today, weekday, text: req.text, wants: req.wants });
}

// ---- strict checks -------------------------------------------------------------------------------------------------

const isDay = (v: unknown): v is Day => typeof v === "string" && /^\d{4}-\d\d-\d\d$/.test(v) && iso(num(v)) === v;
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const keysAre = (o: Record<string, unknown>, keys: string[]) => {
  const ks = Object.keys(o);
  return ks.length === keys.length && keys.every((k) => k in o);
};
const nullOr = <T>(v: unknown, f: (x: unknown) => x is T): v is T | null => v === null || f(v);

/** Placeholders in a string, as written. */
export const placeholdersIn = (s: string): string[] => [...s.matchAll(PLACEHOLDER)].map((m) => m[0]);

/** A day the reply may name: not long past, not years away. */
function nearDay(v: unknown, today: Day): v is Day {
  if (!isDay(v)) return false;
  const d = num(v) - num(today);
  return d >= -31 && d <= 3 * 366;
}

function checkItem(v: unknown, i: number, n: number, req: Omit<ReadRequest, "code">, sent: Set<string>): boolean {
  if (!isObj(v)) return false;
  const keys = [
    "title",
    "of",
    "span",
    "weekly",
    "monthly",
    "vague",
    "hours",
    "flexible",
    "settled",
    "amount",
    "direction",
    "have",
    "everyday",
  ];
  if (!keysAre(v, keys)) return false;
  const { title, of, span, weekly, monthly, vague, hours, flexible, settled, amount, direction, have, everyday } = v;
  const today = req.today;
  if (typeof title !== "string" || !title.trim() || title.length > 120 || /[\n\r]/.test(title)) return false;
  // Every placeholder in a title was sent; nothing in it looks like a figure or a contact.
  if (placeholdersIn(title).some((p) => !sent.has(p)) || leaks(title).length) return false;
  if (of !== null) {
    if (typeof of !== "string") return false;
    const m = /^new:(\d{1,2})$/.exec(of);
    if (m) {
      const k = Number(m[1]);
      if (k >= n || k === i) return false;
    } else if (!req.wants.some((w) => w.id === of)) return false;
  }
  if (span !== null) {
    if (!isObj(span) || !keysAre(span, ["from", "to"])) return false;
    if (!nearDay(span.from, today) || !nullOr(span.to, (x): x is Day => nearDay(x, today))) return false;
    if (span.to !== null && (span.to as Day) < (span.from as Day)) return false;
  }
  if (weekly !== null) {
    if (!isObj(weekly) || !keysAre(weekly, ["days", "times", "from", "until"])) return false;
    const { days, times, from, until } = weekly;
    const okDays = typeof days === "string" && /^[M-][T-][W-][T-][F-][S-][S-]$/.test(days) && days !== "-------";
    const okTimes = typeof times === "number" && Number.isInteger(times) && times >= 1 && times <= 7;
    if (!((okDays && times === null) || (okTimes && days === null))) return false;
    if (!nullOr(from, (x): x is Day => nearDay(x, today)) || !nullOr(until, (x): x is Day => nearDay(x, today)))
      return false;
    if (from !== null && until !== null && (until as Day) < (from as Day)) return false;
  }
  if (monthly !== null) {
    if (!isObj(monthly) || !keysAre(monthly, ["day", "from"])) return false;
    const { day, from } = monthly;
    if (typeof day !== "number" || !Number.isInteger(day) || day < 1 || day > 31) return false;
    if (!nullOr(from, (x): x is Day => nearDay(x, today))) return false;
  }
  if ([span, weekly, monthly].filter((x) => x !== null).length > 1) return false;
  if (typeof vague !== "boolean" || (vague && (span || weekly || monthly))) return false;
  if (hours !== null && (typeof hours !== "number" || !Number.isFinite(hours) || hours < 0 || hours > 24)) return false;
  if (typeof flexible !== "boolean" || typeof settled !== "boolean") return false;
  if (typeof have !== "boolean" || typeof everyday !== "boolean") return false;
  if (amount !== null) {
    if (typeof amount !== "string" || !/^\[\[AMT\d{1,3}\]\]$/.test(amount) || !sent.has(amount)) return false;
    if (direction !== "in" && direction !== "out") return false;
  } else if (direction !== null || have || everyday) return false;
  if (have && (direction !== "in" || weekly || monthly)) return false;
  if (everyday && (direction !== "out" || span || weekly || monthly)) return false;
  return true;
}

/** Claude's answer, accepted only when every field is exactly as promised. Null otherwise: nothing half-checked. */
export function checkReply(raw: unknown, req: Omit<ReadRequest, "code">): ReadReply | null {
  if (!isObj(raw) || !keysAre(raw, ["items"]) || !Array.isArray(raw.items)) return null;
  const items: unknown[] = raw.items;
  if (items.length < 1 || items.length > MAX_ITEMS) return null;
  const sent = new Set([...placeholdersIn(req.text), ...req.wants.flatMap((w) => placeholdersIn(w.title))]);
  if (!items.every((it, i) => checkItem(it, i, items.length, req, sent))) return null;
  return { items: items as WireItem[] };
}

// ---- into items ----------------------------------------------------------------------------------------------------

/**
 * A checked reply, still masked, into proposed items with real values: on the device only. `wantIds` maps the
 * short ids that were sent ("w1") back to the person's own.
 */
export function toReading(
  reply: ReadReply,
  ctx: ReadContext,
  values: Map<string, HiddenValue>,
  wantIds: Map<string, string> = new Map(),
): Reading | null {
  const id = ctx.id ?? (() => crypto.randomUUID());
  const ids = reply.items.map(() => id());
  const basis = { kind: "said" as const, note: "your sentence", on: ctx.today };
  const proposed: Proposed[] = [];
  for (const [i, w] of reply.items.entries()) {
    const title = unmask(w.title, values);
    if (title === null) return null;
    let of: string | null = null;
    if (w.of) {
      const m = /^new:(\d+)$/.exec(w.of);
      of = m ? (ids[Number(m[1])] ?? null) : (wantIds.get(w.of) ?? w.of);
      if (!of) return null;
    }
    const money = w.amount ? values.get(w.amount) : undefined;
    if (w.amount && money?.amount === undefined) return null;
    const sign = w.direction === "out" ? -1 : 1;
    let amount: Item["amount"];
    if (money?.amount !== undefined) {
      const v = money.amount;
      if (w.everyday) amount = Array.isArray(v) ? v : [v, v];
      else if (Array.isArray(v)) return null;
      else amount = v * sign;
    }
    let when: Item["when"] = null;
    if (w.span)
      when = w.span.to && w.span.to !== w.span.from ? { from: w.span.from, to: w.span.to } : { from: w.span.from };
    else if (w.weekly) {
      const rule: Rule = w.weekly.days
        ? { days: w.weekly.days, from: w.weekly.from ?? ctx.today }
        : { n: w.weekly.times ?? 1, from: w.weekly.from ?? ctx.today };
      if (w.weekly.until) rule.until = w.weekly.until;
      when = { rule };
    } else if (w.monthly) when = { rule: { at: w.monthly.day, from: w.monthly.from ?? ctx.today } };
    if (w.have) when = { from: ctx.today };
    const item: Item = {
      id: ids[i] ?? id(),
      of,
      title: title.replace(/'/g, "’"),
      when,
      hours: w.have || w.everyday ? 0 : w.hours,
      yes: w.have ? true : w.settled,
      ...(w.flexible ? { flex: true } : {}),
      ...(amount !== undefined ? { amount } : {}),
      ...(w.have ? { have: true } : {}),
      basis,
    };
    const ask = !when && !w.everyday ? { ask: "when" as const } : {};
    const currency = money?.currency && money.currency !== "INR" ? { currency: money.currency } : {};
    proposed.push({ item, ...ask, ...currency });
  }
  return { proposed, read: "claude" };
}
