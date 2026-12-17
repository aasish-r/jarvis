// Facts to items the days rules understand. Conservative on purpose: a wrong balance is worse than none, so
// anything that does not add up cleanly is left out or asked about, never guessed.

import type { Basis, Day, Item } from "days";
import { iso, lastOfMonth, monday, num, spanOf } from "days";
import { sameCode } from "./letter.ts";
import type { Fact, Found, Unread } from "./types.ts";

type F<K extends Fact["kind"]> = Extract<Fact, { kind: K }>;

export interface ToItemsOptions {
  today: Day;
  /** The person's items already in their weeks. What they said by hand is never doubled or overruled. */
  items: Item[];
  /** How many mails, files or entries were looked at, for the "looked at" count. Defaults to the facts' sources. */
  looked?: number;
  /** Mails that could not be read (`readMail`'s `unread`), handed on in the result so the screen can list them. */
  unread?: Unread[];
}

/** A balance older than this is not today's money (the rules agree: see `moneyFor`). */
const FRESH_DAYS = 7;
/** Weeks of spending to learn the usual week from, and how many must have any data at all. */
const WEEKS_BACK = 12;
const WEEKS_NEEDED = 6;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const short = (d: Day) => `${Number(d.slice(8, 10))} ${MONTHS[Number(d.slice(5, 7)) - 1]}`;
const key = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
/** A short readable id part; long sources (calendar ids) keep a hash of the whole so two never meet. */
function slug(s: string): string {
  const k = key(s).replace(/ /g, "-") || "x";
  if (k.length <= 40) return k;
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 0x01000193);
  return `${k.slice(0, 32)}-${(h >>> 0).toString(36)}`;
}
const letterOf = (ref: string) => ref.split("#")[0] ?? ref;
const kindOf = (f: Fact): Basis["kind"] =>
  /calendar file|\.ics/i.test(f.source)
    ? "file"
    : /google calendar|calendar/i.test(f.source)
      ? "calendar"
      : /statement/i.test(f.source)
        ? "file"
        : "mail";
const basis = (f: Fact, note: string, ref: string): Basis => ({ kind: kindOf(f), note, on: f.on, ref });
/** Who told it and when, in plain words: "HDFC Bank, 15 Dec". Every money item's basis starts with this. */
const told = (f: Fact) => `${f.source}, ${short(f.on)}`;
const round = (n: number) => Math.round(n);
const near = (a: number, b: number, share: number) => Math.abs(a - b) <= Math.max(Math.abs(a), Math.abs(b)) * share;

// --- Same payment told twice --------------------------------------------------------------------------------

/** One payment told by an alert and a statement, or by two banks' mails, counts once. Same mail id: once.
 *  Two payments of the same amount told by the same source stay two: that source would not tell one twice. */
function dedupe<T extends F<"spent"> | F<"income">>(list: T[]): T[] {
  const byRef = new Map<string, T>();
  for (const f of list) byRef.set(f.ref, f);
  const kept: T[] = [];
  const told = new Map<T, Set<string>>();
  for (const f of [...byRef.values()].sort((a, b) => num(a.on) - num(b.on) || (a.ref < b.ref ? -1 : 1))) {
    const twin = kept.find(
      (k) => k.amount === f.amount && Math.abs(num(k.on) - num(f.on)) <= 2 && !told.get(k)?.has(f.source),
    );
    if (twin) told.get(twin)?.add(f.source);
    else {
      kept.push(f);
      told.set(f, new Set([f.source]));
    }
  }
  return kept;
}

/** Money that left one of the person's accounts and arrived in another, the same amount within a day, is
 *  neither spending nor income. */
function ownMoves(spent: F<"spent">[], income: F<"income">[]): Set<Fact> {
  const moves = new Set<Fact>();
  for (const s of spent) {
    if (!s.account || s.amount <= 0) continue;
    const i = income.find(
      (x) =>
        !moves.has(x) &&
        x.account &&
        x.account !== s.account &&
        x.amount === s.amount &&
        Math.abs(num(x.on) - num(s.on)) <= 1,
    );
    if (i) {
      moves.add(s);
      moves.add(i);
    }
  }
  return moves;
}

/**
 * Money back matched to the payment it undoes: the same amount, the same account (or one side naming none), the
 * payment at most 45 days before. A failed payment's marker and a reversal of the same debit are one event, so the
 * reversal is kept. A failed marker that matches nothing moved nothing and is dropped.
 */
function backs(spent: F<"spent">[]): { undone: Set<Fact>; dropped: Set<Fact> } {
  const undone = new Set<Fact>();
  const dropped = new Set<Fact>();
  const sameAcct = (a: F<"spent">, b: F<"spent">) => !a.account || !b.account || a.account === b.account;
  const back = spent.filter((f) => f.amount < 0 && f.back).sort((a, b) => num(a.on) - num(b.on));
  for (const f of back) {
    if (f.back !== "failed") continue;
    const twin = back.find(
      (r) => r.back !== "failed" && r.amount === f.amount && sameAcct(r, f) && Math.abs(num(r.on) - num(f.on)) <= 10,
    );
    if (twin) dropped.add(f);
  }
  for (const f of back) {
    if (dropped.has(f)) continue;
    const paid = spent
      .filter(
        (p) =>
          p.amount === -f.amount &&
          !undone.has(p) &&
          !dropped.has(p) &&
          sameAcct(p, f) &&
          num(p.on) <= num(f.on) &&
          num(f.on) - num(p.on) <= 45,
      )
      .sort((a, b) => num(b.on) - num(a.on))[0];
    if (f.back === "failed") {
      // A payment that failed moved nothing: it and the debit it cancels both go.
      dropped.add(f);
      if (paid) dropped.add(paid);
    } else if (paid) {
      undone.add(paid);
      undone.add(f);
    }
  }
  return { undone, dropped };
}

// --- Repetition: the same source, a similar amount, about a month apart -------------------------------------

interface Repeat {
  name: string;
  amounts: number[];
  days: Day[];
  facts: Fact[];
}

/** Groups seen at least twice, each about a month after the last, with amounts within a fifth of each other. */
function monthly(list: { name: string; amount: number; on: Day; fact: Fact }[]): Repeat[] {
  const groups = new Map<string, typeof list>();
  for (const x of list) groups.set(key(x.name), [...(groups.get(key(x.name)) ?? []), x]);
  const out: Repeat[] = [];
  for (const g of groups.values()) {
    const sorted = [...g].sort((a, b) => num(a.on) - num(b.on));
    // Walk back from the newest, keeping a chain of about-monthly steps with similar amounts.
    const chain = [sorted.at(-1)];
    for (let k = sorted.length - 2; k >= 0; k--) {
      const cur = sorted[k];
      const last = chain.at(-1);
      if (!cur || !last) continue;
      const gap = num(last.on) - num(cur.on);
      if (gap >= 24 && gap <= 37 && near(cur.amount, last.amount, 0.2)) chain.push(cur);
      else if (gap < 24 && near(cur.amount, last.amount, 0.2)) {
        // Twice in one month is not a monthly thing.
        chain.length = 0;
        break;
      }
    }
    const ok = chain.filter((c): c is NonNullable<typeof c> => Boolean(c));
    if (ok.length >= 2)
      out.push({
        name: ok[0]?.name ?? "",
        amounts: ok.map((c) => c.amount),
        days: ok.map((c) => c.on),
        facts: ok.map((c) => c.fact),
      });
  }
  return out;
}

/** The day of the month, read so that 30 Nov and 1 Jan are two days apart, not 29. Money that lands on the same
 *  date each month keeps that date: the 28th of October and of November is the 28th. */
function monthDay(days: Day[], late: boolean): number | null {
  const doms = days.map((d) => Number(d.slice(8, 10)));
  const dlo = Math.min(...doms);
  const dhi = Math.max(...doms);
  // Every one in the month's first 28 days and close together: the dates themselves say the day.
  if (dhi <= 28 && dhi - dlo <= 6) return late ? dhi : dlo;
  const offs = days.map((d) => {
    const n = num(d);
    const dom = Number(d.slice(8, 10));
    return dom >= 20 ? dom - lastOfMonth(n) - 1 : dom;
  });
  const lo = Math.min(...offs);
  const hi = Math.max(...offs);
  if (hi - lo > 6) return null;
  // Income counts on its latest usual day, bills on their earliest: a plan never leans on money arriving early.
  const pick = late ? hi : lo;
  return pick < 0 ? Math.max(1, 32 + pick) : pick;
}

// --- The items ----------------------------------------------------------------------------------------------

export function toItems(facts: Fact[], opts: ToItemsOptions): Found {
  const { today } = opts;
  const now = num(today);
  const existing = opts.items;
  const items: Item[] = [];
  const unsure: Found["unsure"] = [];
  const used = new Set<string>();
  const use = (fs: Fact[]) => {
    for (const f of fs) used.add(letterOf(f.ref));
  };

  const sure: Fact[] = [];
  for (const f of facts) {
    if (f.doubt) unsure.push({ fact: f, why: f.doubt });
    else sure.push(f);
  }
  const of = <K extends Fact["kind"]>(k: K) => sure.filter((f): f is F<K> => f.kind === k);

  // Money in and out, each payment once.
  const allSpent = dedupe(of("spent"));
  const allIncome = dedupe(of("income"));
  const moves = ownMoves(allSpent, allIncome);
  // Refunds, reversals and failed payments cancel what they undo; they never count as spending or income.
  const { undone, dropped } = backs(allSpent);
  const spent = allSpent.filter((f) => !moves.has(f) && !undone.has(f) && !dropped.has(f) && !f.back);
  const income = allIncome.filter((f) => !moves.has(f));
  const paid = of("paid");

  // 2. Income that repeats monthly.
  for (const r of monthly(
    income.map((f) => ({ name: f.salary ? "Salary" : f.from, amount: f.amount, on: f.on, fact: f })),
  )) {
    const at = monthDay(r.days, true);
    const last = r.days[0] as Day;
    if (at === null) {
      unsure.push({
        fact: r.facts[0] as Fact,
        why: `${r.name} comes most months, but not on a steady day. Which day?`,
        ask: "day",
      });
      continue;
    }
    const amount = round(Math.min(...r.amounts));
    const already = existing.some(
      (i) =>
        i.when &&
        "rule" in i.when &&
        i.when.rule.at &&
        typeof i.amount === "number" &&
        i.amount > 0 &&
        near(i.amount, amount, 0.15),
    );
    if (already) continue;
    items.push({
      id: `mail-in-${slug(r.name)}`,
      of: null,
      title: r.name,
      when: { rule: { at, from: iso(num(last) + 1) } },
      hours: 0,
      yes: true,
      amount,
      basis: {
        ...basis(
          r.facts[0] as Fact,
          `${told(r.facts[0] as Fact)}: ${r.days.length} months running, around the ${ordinal(at)}`,
          `in:${key(r.name)}`,
        ),
        on: last,
      },
    });
    use(r.facts);
  }

  // 3. Dues still to come, minus the ones already paid; then bills that repeat monthly.
  const dues = new Map<string, F<"due">>();
  for (const d of of("due")) {
    const k = `${key(d.what)}|${d.due}`;
    const had = dues.get(k);
    if (!had || num(d.on) >= num(had.on)) dues.set(k, d);
  }
  const openDues: F<"due">[] = [];
  for (const d of dues.values()) {
    if (num(d.due) < now) continue;
    const settled = paid.some(
      (p) =>
        num(p.on) >= num(d.on) &&
        num(p.on) <= num(d.due) + 3 &&
        p.amount >= d.amount - 1 &&
        // The same card or account; when either names none, the same sender. One card's payment never clears
        // another card's bill.
        (p.account && d.account ? p.account === d.account : p.source === d.source),
    );
    if (settled) {
      use([d]);
      continue;
    }
    openDues.push(d);
  }

  const bills = monthly(
    spent
      .filter((f) => f.amount > 0 && f.sort !== "self")
      .map((f) => ({ name: f.where, amount: f.amount, on: f.on, fact: f as Fact })),
  ).filter((r) => r.name && !/^(?:payment|refund)$/i.test(r.name));
  const billFacts = new Set<Fact>();
  for (const r of bills) {
    for (const f of r.facts) billFacts.add(f);
    const at = monthDay(r.days, false);
    if (at === null) continue;
    const amount = round(Math.max(...r.amounts));
    const last = r.days[0] as Day;
    const skip: Day[] = [];
    // A one-off due for the same thing in the same month replaces that month's guess.
    for (const d of openDues) {
      if (!key(d.what).includes(key(r.name)) && !key(r.name).includes(key(d.what))) continue;
      const guess = guessDay(d.due, at);
      if (Math.abs(num(guess) - num(d.due)) <= 7) skip.push(guess);
    }
    const already = existing.some(
      (i) =>
        i.when &&
        "rule" in i.when &&
        typeof i.amount === "number" &&
        i.amount < 0 &&
        near(-i.amount, amount, 0.15) &&
        key(i.title) === key(r.name),
    );
    if (already) continue;
    items.push({
      id: `mail-out-${slug(r.name)}`,
      of: null,
      title: r.name,
      when: { rule: { at, from: iso(num(last) + 1), ...(skip.length ? { skip } : {}) } },
      hours: 0,
      yes: true,
      amount: -amount,
      basis: {
        ...basis(
          r.facts[0] as Fact,
          `${told(r.facts[0] as Fact)}: paid ${r.days.length} months running, around the ${ordinal(at)}`,
          `out:${key(r.name)}`,
        ),
        on: last,
      },
    });
    use(r.facts);
  }
  for (const d of openDues) {
    const id = `mail-due-${slug(d.what)}-${d.due}`;
    if (existing.some((i) => i.id === id)) continue;
    items.push({
      id,
      of: null,
      title: d.what,
      when: { from: d.due },
      hours: 0,
      yes: true,
      amount: -round(d.amount),
      // The same due told again by a later reminder keeps its ref, so it is updated, not doubled.
      basis: basis(d, `${told(d)}: due ${short(d.due)}`, `due:${key(d.what)}:${d.due}`),
    });
    use([d]);
  }

  // 4. Bookings: each booking once, cancellations remove it, a stay inside a trip joins that trip.
  items.push(...bookings(of("booking"), today, existing, use));

  // 5. Calendar events with their hours.
  for (const e of of("event")) {
    if (!e.repeats && num(e.to) < now) continue;
    const id = `cal-${slug(e.ref)}`;
    if (existing.some((i) => i.id === id)) continue;
    const r = e.repeats;
    const when: Item["when"] = r
      ? {
          rule: {
            ...(r.days ? { days: r.days } : { at: r.at ?? Number(e.from.slice(8, 10)) }),
            from: e.from,
            ...(r.until ? { until: r.until } : {}),
            ...(r.skip?.length ? { skip: r.skip } : {}),
          },
        }
      : e.to === e.from
        ? { from: e.from }
        : { from: e.from, to: e.to };
    items.push({
      id,
      of: null,
      title: e.title,
      when,
      ...(e.hours === null ? {} : { hours: e.hours }),
      yes: true,
      basis: basis(e, e.source, e.ref),
    });
    use([e]);
  }

  // 6. The usual week of everyday spending, only when enough weeks say something.
  const usual = usualWeek(
    spent.filter((f) => f.sort === undefined && !billFacts.has(f)),
    today,
  );
  if (usual) {
    items.push({
      id: "mail-usual",
      of: null,
      title: "Everyday spending",
      when: null,
      hours: 0,
      yes: true,
      amount: usual.range,
      basis: {
        kind: "mail",
        note: `${[...new Set(usual.facts.map((f) => f.source))].slice(0, 3).join(", ")}: a usual week, from ${usual.weeks} weeks of payments. Payments no mail told me about aren’t in it.`,
        on: today,
        ref: "usual",
      },
    });
    use(usual.facts);
  }

  // 7. Each account's balance: its newest fresh reading, one item per account (the rules sum them and walk
  //    everyday spending from the oldest reading on). Movements since the reading that the rules can't see are
  //    carried in: bills, moves between accounts, money in, card bills paid. Everyday payments are left to the
  //    rules' daily walk when there is a usual week, and a booking's payment to the booking item that carries it.
  const everyday = new Set<Fact>(usual?.facts ?? []);
  const booked = of("booking").filter((x) => x.amount);
  const forBooking = (f: Fact) =>
    f.kind === "spent" && booked.some((x) => x.amount === f.amount && Math.abs(num(x.on) - num(f.on)) <= 2);
  const newest = new Map<string, F<"balance">>();
  for (const x of of("balance")) {
    const had = newest.get(x.account);
    if (!had || num(x.on) > num(had.on) || (x.on === had.on && x.ref > had.ref)) newest.set(x.account, x);
  }
  const fresh = [...newest.values()].filter((x) => num(x.on) <= now && now - num(x.on) <= FRESH_DAYS);
  const said = existing.find((i) => {
    const s = spanOf(i);
    return i.have && s && now - num(s.from) <= FRESH_DAYS && i.basis?.kind !== "mail" && i.basis?.kind !== "file";
  });
  if (said && fresh.length)
    unsure.push({
      fact: fresh[0] as Fact,
      why: "You told me what you have. Should I use what your bank says instead?",
      ask: "swap",
    });
  for (const x of said ? [] : fresh) {
    // Below zero is real (an overdraft) but rare enough to check before any plan leans on it.
    if (x.amount < 0) {
      unsure.push({ fact: x, why: `${x.source} says ${x.account} is below zero. What’s in it?`, ask: "amount" });
      continue;
    }
    // An alert that named no account may be one of the accounts named elsewhere: asked, never counted twice.
    if (!/••/.test(x.account) && fresh.some((o) => o !== x && o.source === x.source && /••/.test(o.account))) {
      unsure.push({ fact: x, why: `${x.source} didn’t say which account this is. What’s in it?`, ask: "amount" });
      continue;
    }
    // Only days after the reading: a same-day payment may already be inside it. A failed payment moved nothing.
    const later = [...allSpent.filter((f) => !dropped.has(f) && f.back !== "failed"), ...allIncome, ...paid].filter(
      (f) =>
        f.account === x.account &&
        num(f.on) > num(x.on) &&
        num(f.on) <= now &&
        !(usual && everyday.has(f)) &&
        !forBooking(f),
    );
    const total = x.amount + later.reduce((s, f) => s + (f.kind === "income" ? f.amount : -f.amount), 0);
    if (total < 0) {
      unsure.push({ fact: x, why: `What I read for ${x.account} doesn’t add up. What’s in it?`, ask: "amount" });
      continue;
    }
    items.push({
      id: `mail-balance-${slug(x.account)}`,
      of: null,
      title: x.account,
      when: { from: x.on },
      hours: 0,
      yes: true,
      have: true,
      amount: round(total),
      basis: {
        kind: kindOf(x),
        note: `${told(x)}${later.length ? `, and ${later.length} payment${later.length > 1 ? "s" : ""} since` : ""}`,
        on: x.on,
        ref: `balance:${key(x.account)}`,
      },
    });
    use([x, ...later]);
  }

  const looked = opts.looked ?? new Set(facts.map((f) => letterOf(f.ref))).size;
  return { items, looked, used: used.size, unsure, unread: opts.unread ?? [] };
}

const ordinal = (n: number) =>
  n >= 31
    ? "end of the month"
    : `${n}${n % 10 === 1 && n !== 11 ? "st" : n % 10 === 2 && n !== 12 ? "nd" : n % 10 === 3 && n !== 13 ? "rd" : "th"}`;

/** The rule's own day in the month of `d` (or the month before or after, whichever is nearest). */
function guessDay(d: Day, at: number): Day {
  const n = num(d);
  const y = Number(d.slice(0, 4));
  const m = Number(d.slice(5, 7)) - 1;
  const options = [-1, 0, 1].map((k) => {
    const first = Date.UTC(y, m + k, 1) / 864e5;
    return iso(first + Math.min(at, lastOfMonth(first)) - 1);
  });
  return options.sort((a, b) => Math.abs(num(a) - n) - Math.abs(num(b) - n))[0] as Day;
}

function bookings(list: F<"booking">[], today: Day, existing: Item[], use: (f: Fact[]) => void): Item[] {
  const now = num(today);
  const sameTrip = (a: F<"booking">, b: F<"booking">) =>
    (a.code && b.code && sameCode(a.code, b.code)) ||
    (a.from === b.from && a.to === b.to && key(a.title) === key(b.title));
  // Newest word about each booking wins: a cancellation after a confirmation removes it, and a schedule change
  // moves it. A schedule change never brings back a booking that was cancelled.
  const live: F<"booking">[] = [];
  const gone: string[] = [];
  for (const b of [...list].sort((x, y) => num(x.on) - num(y.on) || (x.ref < y.ref ? -1 : 1))) {
    const k = live.findIndex((x) => sameTrip(x, b));
    if (b.cancelled && b.code) gone.push(b.code);
    if (b.moved && k < 0 && b.code && gone.some((c) => sameCode(c, b.code as string))) {
      use([b]);
      continue;
    }
    if (b.cancelled) {
      if (k >= 0) live.splice(k, 1);
      // A cancellation that matches nothing by code may still match by dates and kind.
      else {
        const j = live.findIndex((x) => !b.code && x.from === b.from && x.to === b.to && x.sort === b.sort);
        if (j >= 0) live.splice(j, 1);
      }
      use([b]);
      continue;
    }
    if (k >= 0) {
      const had = live[k] as F<"booking">;
      // A later mail may change the dates; the booking was still made (and paid) when it was first told.
      // A schedule change keeps what the booking was called; a bare "Flight" never replaces "Flight to Goa".
      const plain = b.moved || /^(?:flight|train|bus|stay|booking)$/i.test(b.title);
      live[k] = { ...had, ...b, on: had.on, amount: b.amount ?? had.amount, title: plain ? had.title : b.title };
    } else live.push(b);
  }
  const ahead = live.filter((b) => num(b.to) >= now);
  const trips = ahead.filter((b) => b.sort !== "stay" && b.sort !== "table" && b.to > b.from);
  const out: Item[] = [];
  for (const b of ahead) {
    const id = `mail-trip-${slug(b.code ?? `${b.title}-${b.from}`)}`;
    // Something the person already put on exactly these days, with a word in common, is the same trip.
    const words = new Set(
      key(b.title)
        .split(" ")
        .filter((w) => w.length > 2 && !/^(?:flight|train|bus|stay|and|back)$/.test(w)),
    );
    const said = existing.find((i) => {
      const s = spanOf(i);
      return (
        s &&
        s.from === b.from &&
        (s.to ?? s.from) === b.to &&
        key(i.title)
          .split(" ")
          .some((w) => words.has(w))
      );
    });
    if (said || existing.some((i) => i.id === id)) continue;
    const inside = b.sort === "stay" ? trips.find((t) => t.from <= b.from && t.to >= b.to && t !== b) : undefined;
    out.push({
      id,
      of: inside ? `mail-trip-${slug(inside.code ?? `${inside.title}-${inside.from}`)}` : null,
      title: b.title,
      when: b.to === b.from ? { from: b.from } : { from: b.from, to: b.to },
      ...(b.hours ? { hours: b.hours } : {}),
      yes: true,
      // Already paid when booked: the price is shown, and paying on the booking day keeps it out of what is to come.
      ...(b.amount ? { amount: -round(b.amount), pay: b.on } : {}),
      basis: {
        kind: kindOf(b),
        note: `${b.source} booking${b.code ? ` ${b.code}` : ""}`,
        on: b.on,
        ref: b.code ?? b.ref,
      },
    });
    use([b]);
  }
  return out;
}

/** The usual week of everyday spending: the middle half of the weeks that have any payment at all. */
function usualWeek(list: F<"spent">[], today: Day): { range: [number, number]; weeks: number; facts: Fact[] } | null {
  const thisMonday = monday(num(today));
  const start = thisMonday - WEEKS_BACK * 7;
  const inRange = list.filter((f) => num(f.on) >= start && num(f.on) < thisMonday);
  const weekOf = (f: Fact) => Math.floor((num(f.on) - start) / 7);
  const totals = (fs: F<"spent">[]) => {
    const t = new Map<number, number>();
    for (const f of fs) t.set(weekOf(f), (t.get(weekOf(f)) ?? 0) + f.amount);
    return t;
  };
  const first = totals(inRange);
  // A week with no payment at all is unknown, not a week that cost nothing.
  if (first.size < WEEKS_NEEDED) return null;
  const median = (xs: number[]) => {
    const s = [...xs].sort((a, b) => a - b);
    const m = Math.floor(s.length / 2);
    return s.length % 2 ? (s[m] as number) : ((s[m - 1] as number) + (s[m] as number)) / 2;
  };
  // One payment bigger than a whole usual week is a one-off: a phone, a flight, a deposit.
  const typical = median([...first.values()]);
  const everyday = inRange.filter((f) => f.amount <= typical);
  const weeks = totals(everyday);
  if (weeks.size < WEEKS_NEEDED) return null;
  const sorted = [...weeks.values()].map((v) => Math.max(0, v)).sort((a, b) => a - b);
  const q = (p: number) =>
    sorted[Math.min(sorted.length - 1, Math.max(0, Math.round(p * (sorted.length - 1))))] as number;
  const r100 = (n: number, up: boolean) => (up ? Math.ceil(n / 100) : Math.floor(n / 100)) * 100;
  const low = r100(q(0.25), false);
  const high = Math.max(low, r100(q(0.75), true));
  return { range: [low, high], weeks: weeks.size, facts: everyday };
}
