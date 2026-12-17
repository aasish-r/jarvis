// The app's own decisions, where a mistake would lose an edit, ask for the wrong figure, or read money wrong.
// Every person and amount here is invented.
import type { Item } from "days";
import { describe, expect, it } from "vitest";
import { rebase, sniff, withHues } from "../src/app/logic.ts";
import { guessCurrency, missingFigure, readAmount } from "../src/app/money.ts";
import { readCopy } from "../src/app/saved.ts";

const it_ = (id: string, rest: Partial<Item> = {}): Item => ({
  id,
  of: null,
  title: id,
  when: null,
  yes: true,
  ...rest,
});

describe("keeping in step while the person edits", () => {
  const a = it_("a");
  const b = it_("b");
  const c = it_("c");

  it("takes what the keep sent when nothing changed here meanwhile", () => {
    const base = [a, b];
    const got = [a, b, c];
    expect(rebase(base, base, got)).toBe(got);
  });

  it("keeps an edit made here while the sync was out", () => {
    const base = [a, b];
    const edited = { ...b, title: "Bee" };
    const now = [a, edited];
    const got = [a, b, c];
    expect(rebase(base, now, got)).toEqual([a, edited, c]);
  });

  it("keeps something added here, and what arrived from elsewhere", () => {
    const base = [a];
    const now = [a, b];
    expect(rebase(base, now, [a, c]).map((i) => i.id)).toEqual(["a", "c", "b"]);
  });

  it("does not bring back something removed here while the sync was out", () => {
    const base = [a, b];
    const now = [a];
    expect(rebase(base, now, [a, b, c]).map((i) => i.id)).toEqual(["a", "c"]);
  });

  it("lets another device's removal stand when nothing changed here", () => {
    const base = [a, b];
    expect(rebase(base, base, [a]).map((i) => i.id)).toEqual(["a"]);
  });
});

describe("colours for new wants", () => {
  it("gives each new want the least used colour, and leaves pieces and money alone", () => {
    const have = [it_("x", { hue: "teal" }), it_("y", { hue: "amber" })];
    const out = withHues(
      [it_("w1"), it_("w2"), it_("p", { of: "w1" }), it_("bank", { have: true, amount: 100, hours: 0 })],
      have,
    );
    expect(out[0]?.hue).not.toBe("teal");
    expect(out[0]?.hue).not.toBe("amber");
    expect(out[1]?.hue).not.toBe(out[0]?.hue);
    expect(out[2]?.hue).toBeUndefined();
    expect(out[3]?.hue).toBeUndefined();
  });

  it("keeps a colour the item already has", () => {
    expect(withHues([it_("w", { hue: "pink" })], [])[0]?.hue).toBe("pink");
  });
});

describe("what kind of file was dropped", () => {
  it("knows a calendar, a mailbox, one mail and a statement", () => {
    expect(sniff("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")).toBe("ics");
    expect(sniff("From someone@example.com Tue Dec 15 09:00:00 2026\nSubject: hi\n\nbody")).toBe("mbox");
    expect(sniff("Received: from mx\nFrom: Bank <a@example.com>\nSubject: Alert\n\nRs 10 debited")).toBe("eml");
    expect(sniff("Date,Narration,Withdrawal,Deposit,Balance\n01/12/26,UPI,450,,40000")).toBe("csv");
  });
});

describe("reading an amount the person typed", () => {
  it("reads the ways people write money", () => {
    expect(readAmount("52k")?.value).toBe(52000);
    expect(readAmount("52,000")?.value).toBe(52000);
    expect(readAmount("₹1.2 lakh")).toEqual({ value: 120000, currency: "INR" });
    expect(readAmount("$2,000")).toEqual({ value: 2000, currency: "USD" });
  });

  it("reads a usual week as a range, with the unit on the second figure covering the first", () => {
    expect(readAmount("3-5k")?.value).toEqual([3000, 5000]);
    expect(readAmount("3 to 5k")?.value).toEqual([3000, 5000]);
    expect(readAmount("3000 to 5000")?.value).toEqual([3000, 5000]);
    expect(readAmount("3k to 5k")?.value).toEqual([3000, 5000]);
  });

  it("refuses what it can't read, rather than guess", () => {
    expect(readAmount("")).toBeNull();
    expect(readAmount("some")).toBeNull();
    expect(readAmount("52k or 60k")).toBeNull();
  });
});

describe("the one figure to ask for", () => {
  const today = "2026-12-17";
  it("asks for the bank first, then pay, then a usual week, then nothing", () => {
    expect(missingFigure([], today)).toBe("bank");
    const bank = it_("bank", { have: true, amount: 52000, when: { from: "2026-12-16" }, hours: 0 });
    expect(missingFigure([bank], today)).toBe("pay");
    const pay = it_("pay", { amount: 90000, hours: 0, when: { rule: { at: 31, from: today } } });
    expect(missingFigure([bank, pay], today)).toBe("usual");
    const usual = it_("usual", { amount: [3000, 5000], hours: 0 });
    expect(missingFigure([bank, pay, usual], today)).toBeNull();
  });

  it("does not trust a balance older than a week to stand for today", () => {
    const old = it_("bank", { have: true, amount: 52000, when: { from: "2026-12-01" }, hours: 0 });
    expect(missingFigure([old], today)).toBe("bank");
  });
});

describe("the person's currency", () => {
  it("guesses from the region of their languages, India first", () => {
    expect(guessCurrency(["en-IN"], "")).toBe("INR");
    // A phone in India set to British or American English.
    expect(guessCurrency(["en-GB"], "Asia/Kolkata")).toBe("INR");
    expect(guessCurrency(["en-US"], "Asia/Calcutta")).toBe("INR");
    expect(guessCurrency(["en-GB"], "Europe/London")).toBe("GBP");
    expect(guessCurrency(["en-GB", "en"], "")).toBe("GBP");
    expect(guessCurrency(["de-DE"], "")).toBe("EUR");
    expect(guessCurrency(["en"], "")).toBe("INR");
    expect(guessCurrency(["hi", "en-US"], "")).toBe("USD");
  });
});

describe("a saved copy", () => {
  it("opens only our own copies, and drops anything that isn't an item", () => {
    expect(readCopy("not json")).toBeNull();
    expect(readCopy(JSON.stringify({ items: [] }))).toBeNull();
    const got = readCopy(JSON.stringify({ jarvis: 1, items: [it_("a"), { nope: true }], currency: "GBP" }));
    expect(got?.items.map((i) => i.id)).toEqual(["a"]);
    expect(got?.currency).toBe("GBP");
  });
});
