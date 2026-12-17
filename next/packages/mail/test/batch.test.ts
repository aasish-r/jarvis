// A batch of mails to items: money back cancels what it undoes, a balance below zero or with no account asks, a
// schedule change moves a booking, and every mail that couldn't be read is listed. Every name and figure is made up.
import { type Day, type Item, moneySum } from "days";
import { describe, expect, it } from "vitest";
import { type Fact, type Letter, readMail, toItems } from "../src/index.ts";

const today = "2026-12-17";
let n = 0;
const L = (from: string, subject: string, on: Day, text: string): Letter => ({
  id: `b${++n}`,
  from,
  subject,
  on,
  text,
});
const HDFC = "HDFC Bank InstaAlerts <alerts@hdfcbank.net>";
const ICICI = "ICICI Bank <alerts@icicibank.com>";
const INDIGO = "IndiGo <reservations@customer.goindigo.in>";

const run = (letters: Letter[], items: Item[] = []) => {
  const r = readMail(letters);
  return { ...toItems(r.facts, { today, items, looked: letters.length, unread: r.unread }), facts: r.facts };
};
const balanceOf = (items: Item[], title: string) => items.find((i) => i.have && i.title === title)?.amount;

const reading = (on: Day, amount: string) =>
  L(
    HDFC,
    "Balance",
    on,
    `Dear Customer, the available balance in your HDFC Bank account ending 4821 is Rs. ${amount}.`,
  );
const debit = (on: Day, amount: string, to = "SHOPPERS STOP") =>
  L(HDFC, "Debit alert", on, `Rs.${amount} has been debited from account 4821 to ${to} on ${on.slice(8)}-12-26.`);

describe("money back", () => {
  it("a reversal cancels the debit it undoes: the balance is as if neither happened", () => {
    const { items } = run([
      reading("2026-12-10", "50,000.00"),
      debit("2026-12-11", "2,000.00"),
      L(
        HDFC,
        "Reversal",
        "2026-12-13",
        "Dear Customer, Rs.2,000.00 debited on 11-12-26 from your account XX4821 has been reversed to your account on 13-12-26.",
      ),
    ]);
    expect(balanceOf(items, "HDFC Bank account ••4821")).toBe(50000);
  });

  it("a reversal of a debit from before the reading is money back", () => {
    const { items } = run([
      debit("2026-12-08", "2,000.00"),
      reading("2026-12-10", "50,000.00"),
      L(
        HDFC,
        "Reversal",
        "2026-12-13",
        "Dear Customer, Rs.2,000.00 debited on 08-12-26 from your account XX4821 has been reversed to your account on 13-12-26.",
      ),
    ]);
    expect(balanceOf(items, "HDFC Bank account ••4821")).toBe(52000);
  });

  it("a failed payment cancels its debit, never adds; told twice (failed, then reversed) it still counts once", () => {
    const failed = L(
      HDFC,
      "Transaction failed",
      "2026-12-12",
      "Your payment of Rs 2,000.00 from a/c XX4821 to SHOPPERS STOP failed. The debited amount will be reversed within 3 working days.",
    );
    const reversed = L(
      HDFC,
      "Reversal",
      "2026-12-14",
      "Rs 2,000.00 has been credited to your account XX4821 on 14-12-26 as reversal of a failed transaction.",
    );
    const base = [reading("2026-12-10", "50,000.00"), debit("2026-12-11", "2,000.00")];
    expect(balanceOf(run([...base, failed]).items, "HDFC Bank account ••4821")).toBe(50000);
    expect(balanceOf(run([...base, failed, reversed]).items, "HDFC Bank account ••4821")).toBe(50000);
    // Alone, a failed payment moved nothing.
    expect(balanceOf(run([reading("2026-12-10", "50,000.00"), failed]).items, "HDFC Bank account ••4821")).toBe(50000);
  });

  it("a refunded purchase never becomes a monthly bill", () => {
    const { items } = run([
      debit("2026-10-05", "649.00", "NETFLIX"),
      debit("2026-11-05", "649.00", "NETFLIX"),
      L(
        HDFC,
        "Refund",
        "2026-11-07",
        "Rs.649.00 debited on 05-11-26 from your account XX4821 towards NETFLIX has been reversed to your account on 07-11-26.",
      ),
    ]);
    expect(items.some((i) => i.title === "Netflix")).toBe(false);
  });
});

describe("balances that ask", () => {
  it("a balance below zero is asked about, never counted", () => {
    const r = run([
      L(
        ICICI,
        "Debit alert",
        "2026-12-15",
        "ICICI Bank Acct XX3390 debited for Rs 4,000.00 on 15-Dec-26; Info: ATM*CASH WDL. Avl Bal: INR 2,310.55 Dr.",
      ),
    ]);
    expect(r.items.filter((i) => i.have)).toEqual([]);
    expect(r.unsure).toEqual([
      expect.objectContaining({
        why: "ICICI Bank says ICICI Bank account ••3390 is below zero. What’s in it?",
        ask: "amount",
      }),
    ]);
  });

  it("two accounts at one bank stay two; a reading naming no account beside them asks", () => {
    const r = run([
      reading("2026-12-14", "18,200.00"),
      L(
        HDFC,
        "Balance",
        "2026-12-15",
        "Dear Customer, the available balance in your HDFC Bank account ending 9035 is Rs. 2,40,500.00 as of 15-Dec-2026.",
      ),
    ]);
    expect(r.items.filter((i) => i.have).map((i) => [i.title, i.amount])).toEqual([
      ["HDFC Bank account ••4821", 18200],
      ["HDFC Bank account ••9035", 240500],
    ]);
    const idfc = (text: string, on: Day) =>
      L("IDFC FIRST Bank <transaction.alerts@idfcfirstbank.com>", "UPI debit", on, text);
    const unnamed = idfc("₹ 299.00 debited via UPI to BOOKMYSHOW on 15/12/2026. Avl Bal: ₹ 8,214.90", "2026-12-15");
    const alone = run([unnamed]);
    expect(balanceOf(alone.items, "IDFC FIRST Bank account")).toBe(8215);
    const beside = run([unnamed, idfc("Your A/c XX1122 balance is ₹ 12,000.00 as on 14-12-2026.", "2026-12-14")]);
    expect(balanceOf(beside.items, "IDFC FIRST Bank account")).toBeUndefined();
    expect(beside.unsure.map((u) => u.why)).toContain(
      "IDFC FIRST Bank didn’t say which account this is. What’s in it?",
    );
  });
});

describe("bookings", () => {
  const booked = L(
    INDIGO,
    "Booking confirmed - PNR Q4RT7K",
    "2026-12-10",
    "Your booking is confirmed. PNR: Q4RT7K. 6E 6134 BLR → GOI 23 Jan 2027 07:15. Total fare: INR 5,430.00",
  );
  const moved = L(
    INDIGO,
    "Schedule change for PNR Q4RT7K",
    "2026-12-15",
    "Dear Meera, your flight 6E 6134 on 23 Jan 2027, PNR Q4RT7K, has been rescheduled. New departure: 24 Jan 2027 at 09:40.",
  );
  const cancelled = L(
    INDIGO,
    "Flight cancelled",
    "2026-12-12",
    "Your flight 6E 6134 with PNR Q4RT7K on 23 Jan 2027 has been cancelled. Refund of INR 5,430.00 will be processed.",
  );

  it("a schedule change moves the booking and keeps its name and price", () => {
    const trip = run([booked, moved]).items.find((i) => i.basis?.ref === "Q4RT7K");
    expect(trip).toMatchObject({ title: "Flight to Goa", when: { from: "2027-01-24" }, amount: -5430 });
  });

  it("a schedule change never brings back a cancelled booking", () => {
    expect(run([booked, cancelled, moved]).items.filter((i) => i.basis?.ref === "Q4RT7K")).toEqual([]);
  });

  it("a cancellation finds a dotted code written without its dots", () => {
    const stay = L(
      "Booking.com <noreply@booking.com>",
      "Confirmed",
      "2026-12-09",
      "Confirmation number: 4410.552.096\nCheck-in: 29 Jan 2027\nCheck-out: 31 Jan 2027\nTotal price ₹ 9,800",
    );
    const off = L(
      "Booking.com <noreply@booking.com>",
      "Your booking has been cancelled",
      "2026-12-14",
      "Your booking 4410552096 has been cancelled. Confirmation number: 4410552096.",
    );
    expect(run([stay]).items).toHaveLength(1);
    expect(run([stay, off]).items).toEqual([]);
  });
});

describe("bills", () => {
  it("one card's payment never clears another card's bill", () => {
    const { items } = run([
      L(
        "SBI Card <statements@sbicard.com>",
        "Statement",
        "2026-12-12",
        "Statement for SBI Card ending 4111. Total Amt Due: Rs. 12,300.50. Min Amt Due: Rs. 615.00. Payment Due Date: 02-Jan-2027.",
      ),
      L(
        "Kotak Mahindra Bank <cardstatement@kotak.com>",
        "Your Kotak credit card statement",
        "2026-12-13",
        "Card XX7731. Total Amount Due: Rs 2,980.00. Minimum Amount Due: Rs 149.00. Payment Due Date: 06-Jan-2027.",
      ),
      L(
        "SBI Card <statements@sbicard.com>",
        "Payment received",
        "2026-12-15",
        "Payment of Rs 12,300.50 received towards your SBI Credit Card ending 4111 on 15/12/2026.",
      ),
    ]);
    expect(items.map((i) => [i.title, i.amount, i.when])).toEqual([
      ["Kotak card ••7731 bill", -2980, { from: "2027-01-06" }],
    ]);
  });
});

describe("what a screen can show", () => {
  const letters = [
    reading("2026-12-15", "18,200.00"),
    L(
      "ICICI Bank <credit_cards@icicibank.com>",
      "Your credit card statement",
      "2026-12-14",
      "Statement for card ending 6620. Total amount due Rs 18,430.00. Minimum amount due Rs 920.00. Payment due date 08 Jan 2027.",
    ),
    L(
      "Netflix <info@netflix.com>",
      "Your plan renews",
      "2026-12-14",
      "Your Netflix plan will renew on 3 January 2027 for Rs 649.",
    ),
    L(
      "OneCard <noreply@getonecard.app>",
      "Payment reminder",
      "2026-12-16",
      "Minimum amount due of ₹ 1,560 on your OneCard ending 8890 is due on 03 Jan 2027.",
    ),
    L(
      HDFC,
      "Alert",
      "2026-12-12",
      "Transaction of USD 20.00 at FIGMA.COM on your HDFC Bank Credit Card ending 7712 on 12-12-26.",
    ),
    L(
      INDIGO,
      "Your flight has been rescheduled",
      "2026-12-15",
      "Your flight 6E 6134 on 23 Jan 2027, PNR Q4RT7K, has been rescheduled.",
    ),
    L(HDFC, "OTP", "2026-12-12", "482910 is the OTP for your transaction of Rs 4,500.00. Do not share."),
  ];

  it("lists the mails it couldn't read, with who, when and what about, and none of their words", () => {
    const r = run(letters);
    expect(r.unread).toEqual([
      { from: "OneCard", on: "2026-12-16", about: "money" },
      { from: "HDFC Bank", on: "2026-12-12", about: "money" },
      { from: "IndiGo", on: "2026-12-15", about: "booking" },
    ]);
  });

  it("gives every money item a basis in plain words, who and when first, and dates each due on its day", () => {
    const r = run(letters);
    const money = r.items.filter((i) => i.amount !== undefined);
    expect(money.map((i) => [i.title, i.basis?.note, i.when])).toEqual([
      ["ICICI Bank card ••6620 bill", "ICICI Bank, 14 Dec: due 8 Jan", { from: "2027-01-08" }],
      ["Netflix", "Netflix, 14 Dec: due 3 Jan", { from: "2027-01-03" }],
      ["HDFC Bank account ••4821", "HDFC Bank, 15 Dec", { from: "2026-12-15" }],
    ]);
  });

  it("lets a screen show exactly what a money line is made of", () => {
    const r = run(letters);
    const salary: Item = {
      id: "pay",
      of: null,
      title: "Salary",
      hours: 0,
      yes: true,
      amount: 60000,
      when: { rule: { at: 1, from: "2026-12-01" } },
    };
    const trip: Item = {
      id: "t",
      of: null,
      title: "Goa",
      yes: false,
      amount: -10000,
      when: { from: "2027-02-06", to: "2027-02-07" },
    };
    const s = moneySum([...r.items, salary], today, trip);
    expect(s?.parts.map((p) => p.title)).toEqual(
      expect.arrayContaining(["HDFC Bank account ••4821", "Goa", "Netflix", "ICICI Bank card ••6620 bill", "Salary"]),
    );
    expect(s?.parts.reduce((t, p) => t + p.effect, 0)).toBe(s?.figure);
    expect(s?.money).toMatchObject({ month: "February" });
  });
});

describe("counts", () => {
  it("never counts a mail whose facts were all wrong to read", () => {
    const facts: Fact[] = readMail([
      L(
        "Netflix <info@netflix.com>",
        "Price update",
        "2026-12-14",
        "Our prices are changing. From 1 February 2027 Standard will cost Rs 549 a month. No action is needed.",
      ),
    ]).facts;
    expect(facts).toEqual([]);
  });
});
