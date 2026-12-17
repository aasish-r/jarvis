// Facts to items. Invented accounts and figures. A wrong balance is worse than none, so most cases here are
// about what must NOT become an item.
import { type Item, moneyFor, plus, spanOf } from "days";
import { describe, expect, it } from "vitest";
import { type Fact, toItems } from "../src/index.ts";

const today = "2026-12-17"; // a Thursday
let n = 0;
const ref = () => `mail${++n}#0`;
const HD = "HDFC Bank account ••4821";
const SB = "SBI account ••6612";

const bal = (on: string, amount: number, account = HD, source = "HDFC Bank"): Fact => ({
  kind: "balance",
  ref: ref(),
  on,
  source,
  account,
  amount,
});
const spent = (on: string, amount: number, where: string, extra: Partial<Fact> = {}): Fact =>
  ({ kind: "spent", ref: ref(), on, source: "HDFC Bank", account: HD, amount, where, ...extra }) as Fact;
const income = (on: string, amount: number, from: string, extra: Partial<Fact> = {}): Fact =>
  ({ kind: "income", ref: ref(), on, source: "SBI", account: SB, amount, from, ...extra }) as Fact;
const due = (on: string, what: string, amount: number, dueOn: string, account?: string): Fact => ({
  kind: "due",
  ref: ref(),
  on,
  source: "SBI Card",
  what,
  amount,
  due: dueOn,
  ...(account ? { account } : {}),
});
const booking = (on: string, title: string, from: string, to: string, extra: Partial<Fact> = {}): Fact =>
  ({ kind: "booking", ref: ref(), on, source: "IndiGo", title, from, to, ...extra }) as Fact;

const run = (facts: Fact[], items: Item[] = []) => toItems(facts, { today, items });
const byId = (items: Item[], id: string) => items.find((i) => i.id === id);

/** Everyday payments in `weeks` of the 12 weeks before this one, a few a week. */
function everyday(weeks: number[], perWeek: number[] = [600, 450, 900]): Fact[] {
  const out: Fact[] = [];
  for (const w of weeks)
    perWeek.forEach((a, k) => {
      out.push(spent(plus("2026-12-14", -7 * w + k), a + w * 10, `Cafe ${k}`));
    });
  return out;
}

describe("balances", () => {
  it("keeps the newest reading of each account, one item each, and skips stale ones", () => {
    const { items } = run([
      bal("2026-12-12", 38000),
      bal("2026-12-15", 40000),
      bal("2026-12-14", 102330, SB, "SBI"),
      bal("2026-11-30", 999999, "Kotak account ••2047", "Kotak"),
    ]);
    const have = items.filter((i) => i.have);
    expect(have.map((i) => [i.title, i.amount, spanOf(i)?.from])).toEqual([
      [HD, 40000, "2026-12-15"],
      [SB, 102330, "2026-12-14"],
    ]);
    expect(new Set(have.map((i) => i.basis?.ref)).size).toBe(2);
  });

  it("carries a reading forward by bills and money in told after it, not by the same day's", () => {
    const { items } = run([
      bal("2026-12-12", 50000),
      spent("2026-12-12", 999, "Same Day Shop"),
      spent("2026-12-14", 25000, "Asha Rentals", { sort: "bill" }),
      income("2026-12-15", 3000, "Ravi", { account: HD }),
    ]);
    expect(byId(items, "mail-balance-hdfc-bank-account-4821")?.amount).toBe(50000 - 25000 + 3000);
  });

  it("asks instead of adding when the person already said what they have", () => {
    const mine: Item = {
      id: "cash",
      of: null,
      title: "What I have",
      when: { from: "2026-12-16" },
      yes: true,
      have: true,
      amount: 60000,
    };
    const found = run([bal("2026-12-15", 40000)], [mine]);
    expect(found.items.filter((i) => i.have)).toHaveLength(0);
    expect(found.unsure).toHaveLength(1);
  });

  it("never makes a negative balance", () => {
    const found = run([bal("2026-12-12", 1000), spent("2026-12-14", 25000, "Asha Rentals", { sort: "bill" })]);
    expect(found.items.filter((i) => i.have)).toHaveLength(0);
    expect(found.unsure).toHaveLength(1);
  });
});

describe("repetition", () => {
  it("finds a monthly salary near the end of the month, counted on its latest usual day", () => {
    const { items } = run([
      income("2026-09-30", 84500, "Northwind Tech", { salary: true }),
      income("2026-10-30", 86000, "Northwind Tech", { salary: true }),
      income("2026-11-27", 84500, "Northwind Tech", { salary: true }),
    ]);
    const pay = byId(items, "mail-in-salary");
    expect(pay?.amount).toBe(84500);
    expect(pay?.when).toEqual({ rule: { at: 31, from: "2026-11-28" } });
    expect(pay?.hours).toBe(0);
  });

  it("keeps the day money lands on when it is the same each month", () => {
    const { items } = run([
      income("2026-10-28", 61000, "Larkspur Foods", { salary: true }),
      income("2026-11-28", 61000, "Larkspur Foods", { salary: true }),
      ...["2026-10-15", "2026-11-15"].map((d) => spent(d, 1800, "BIL*TATAPOWER ELECTRICITY")),
    ]);
    const pay = byId(items, "mail-in-salary");
    expect(pay?.when).toEqual({ rule: { at: 28, from: "2026-11-29" } });
    // Who told it and when, in plain words, first.
    expect(pay?.basis?.note).toBe("SBI, 28 Nov: 2 months running, around the 28th");
    const bill = items.find((i) => typeof i.amount === "number" && i.amount < 0);
    expect(bill?.when).toMatchObject({ rule: { at: 15 } });
  });

  it("does not call two payments ten days apart monthly", () => {
    const { items } = run([income("2026-11-20", 5000, "Ravi"), income("2026-11-30", 5000, "Ravi")]);
    expect(items).toHaveLength(0);
  });

  it("finds rent paid monthly and keeps it out of everyday spending", () => {
    const rent = ["2026-09-01", "2026-10-01", "2026-11-02", "2026-12-01"].map((d) => spent(d, 25000, "Asha Rentals"));
    const { items } = run([...rent, ...everyday([1, 2, 3, 4, 5, 6, 7])]);
    const r = byId(items, "mail-out-asha-rentals");
    expect(r?.amount).toBe(-25000);
    expect(r?.when).toEqual({ rule: { at: 1, from: "2026-12-02" } });
    const usual = byId(items, "mail-usual")?.amount as [number, number];
    expect(usual[1]).toBeLessThan(5000);
  });
});

describe("dues", () => {
  it("drops a card bill that was paid, keeps one still to come, and forgets past ones", () => {
    const card = "SBI Card ••9921";
    const { items } = run([
      due("2026-12-11", "SBI Card ••9921 bill", 41980.5, "2027-01-02", card),
      {
        kind: "paid",
        ref: ref(),
        on: "2026-12-16",
        source: "SBI Card",
        what: "SBI Card card bill",
        amount: 41980.5,
        account: card,
      },
      due("2026-12-20", "Bajaj Finserv EMI", 6870, "2027-01-05"),
      due("2026-11-01", "Old bill", 500, "2026-11-10"),
    ]);
    expect(items.map((i) => [i.title, i.amount, i.when])).toEqual([
      ["Bajaj Finserv EMI", -6870, { from: "2027-01-05" }],
    ]);
  });
});

describe("bookings", () => {
  it("removes a booking its cancellation names, and counts two mails about one booking once", () => {
    const { items } = run([
      booking("2026-12-10", "Goa and back", "2027-01-15", "2027-01-17", {
        code: "K7QX2M",
        amount: 9720,
        sort: "flight",
      }),
      booking("2026-12-11", "Goa and back", "2027-01-15", "2027-01-17", { code: "K7QX2M", sort: "flight" }),
      booking("2026-12-14", "Booking", "2026-12-14", "2026-12-14", { code: "K7QX2M", cancelled: true }),
      booking("2026-12-10", "Delhi and back", "2027-02-05", "2027-02-08", {
        code: "AB12CD",
        amount: 12450,
        sort: "flight",
      }),
      booking("2026-12-11", "Delhi and back", "2027-02-05", "2027-02-08", { code: "AB12CD", sort: "flight" }),
    ]);
    expect(items.map((i) => i.title)).toEqual(["Delhi and back"]);
    expect(items[0]).toMatchObject({
      amount: -12450,
      pay: "2026-12-10",
      yes: true,
      when: { from: "2027-02-05", to: "2027-02-08" },
    });
    expect(items[0]?.hours).toBeUndefined();
  });

  it("puts a stay inside a trip under that trip", () => {
    const { items } = run([
      booking("2026-12-10", "Delhi and back", "2027-02-05", "2027-02-08", { code: "AB12CD", sort: "flight" }),
      booking("2026-12-10", "Stay at Lotus Inn", "2027-02-05", "2027-02-07", { code: "H881", sort: "stay" }),
    ]);
    expect(byId(items, "mail-trip-h881")?.of).toBe("mail-trip-ab12cd");
  });

  it("does not add a trip the person already put on the same days", () => {
    const mine: Item = { id: "goa", of: null, title: "Goa", when: { from: "2027-01-15", to: "2027-01-17" }, yes: true };
    const { items } = run(
      [booking("2026-12-10", "Goa and back", "2027-01-15", "2027-01-17", { code: "K7QX2M" })],
      [mine],
    );
    expect(items).toHaveLength(0);
  });
});

describe("everyday spending", () => {
  it("is left out with fewer than six weeks of payments: an empty week is unknown, not zero", () => {
    const { items } = run(everyday([1, 3, 5, 7, 9]));
    expect(byId(items, "mail-usual")).toBeUndefined();
  });

  it("is a weekly range from the weeks that have payments, leaving out one-off large ones and moves", () => {
    const { items } = run([
      ...everyday([1, 2, 3, 5, 6, 8, 9]),
      spent("2026-11-20", 64000, "Phone Store"),
      spent("2026-11-21", 20000, "Own Savings", { sort: "self" }),
      spent("2026-11-22", 5000, "Groww", { sort: "invest" }),
    ]);
    const usual = byId(items, "mail-usual");
    expect(usual?.when).toBeNull();
    const [low, high] = (usual?.amount ?? [0, 0]) as [number, number];
    expect(low).toBeGreaterThanOrEqual(1900);
    expect(high).toBeLessThanOrEqual(2300);
    expect(low).toBeLessThanOrEqual(high);
  });
});

describe("one payment told twice", () => {
  it("counts an alert and a statement line once, but two same-day payments from one bank twice", () => {
    const alert = spent("2026-12-13", 1200, "Power Co", { sort: "bill" });
    const line = { ...spent("2026-12-14", 1200, "Power Co", { sort: "bill" }), source: "HDFC Bank statement" } as Fact;
    const once = run([bal("2026-12-12", 50000), alert, line]).items[0]?.amount;
    expect(once).toBe(48800);
    const twice = run([bal("2026-12-12", 50000), alert, spent("2026-12-13", 1200, "Power Co", { sort: "bill" })])
      .items[0]?.amount;
    expect(twice).toBe(47600);
  });

  it("treats the same amount leaving one account and arriving in another as a move, not income", () => {
    const { items } = run([
      ...["2026-10-05", "2026-11-05", "2026-12-05"].flatMap((d) => [
        spent(d, 10000, "Meera K"),
        income(d, 10000, "Meera K"),
      ]),
    ]);
    expect(items).toHaveLength(0);
  });
});

describe("questions, counts and the rules", () => {
  it("turns facts it doubts into questions", () => {
    const f = {
      ...booking("2026-12-10", "Flight to Goa", "2027-01-16", "2027-01-16"),
      doubt: "Forwarded to you: is this yours?",
    };
    const found = run([f as Fact]);
    expect(found.items).toHaveLength(0);
    expect(found.unsure).toEqual([{ fact: f, why: "Forwarded to you: is this yours?" }]);
  });

  it("counts letters looked at and used", () => {
    const found = toItems([bal("2026-12-15", 40000), spent("2026-12-01", 5, "Tea")], { today, items: [], looked: 214 });
    expect(found.looked).toBe(214);
    expect(found.used).toBe(1);
  });

  it("gives the money rules what they need to say something about a priced try", () => {
    const facts = [
      bal("2026-12-15", 40000),
      income("2026-10-30", 84500, "Northwind Tech", { salary: true }),
      income("2026-11-28", 84500, "Northwind Tech", { salary: true }),
      ...everyday([1, 2, 3, 4, 5, 6, 7]),
    ];
    const { items } = run(facts);
    const trip: Item = {
      id: "goa",
      of: null,
      title: "Goa",
      when: { from: "2027-01-15", to: "2027-01-17" },
      yes: false,
      amount: -15000,
    };
    const money = moneyFor(items, today, trip);
    expect(money?.kind).not.toBe("unseen");
    expect(money?.kind).not.toBe("no-usual");
    // Every item says what it rests on.
    for (const i of items) expect(i.basis?.note).toBeTruthy();
  });
});
