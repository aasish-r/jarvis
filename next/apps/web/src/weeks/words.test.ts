import type { Item, Money, Piece, Verdict } from "days";
import { describe, expect, it } from "vitest";
import { basisWords, midSentence, moneyDetail, moneyLine, ruleWords, spanWords, whenWords, yesWords } from "./words.ts";

const goa: Item = { id: "goa", of: null, title: "Goa", when: { from: "2027-01-15", to: "2027-01-17" }, yes: false };
const piece = (title: string, state: Piece["state"]): Piece => {
  const item: Item = { id: title, of: "race", title, when: null, yes: true, hours: 2 };
  return { key: `${title}@x`, item, want: "race", from: "2027-01-13", to: "2027-01-13", was: "2027-01-16", state };
};
const verdict = (v: Partial<Verdict>): Verdict => ({
  trying: goa,
  weeks: { pieces: [], clash: [] },
  moved: [],
  lost: [],
  money: null,
  headline: "",
  ...v,
});

describe("the Yes button says what it accepts", () => {
  it("names what moves", () => {
    expect(yesWords(verdict({ moved: [piece("Long run", "moved")], lost: [piece("Shop hours", "lost")] }))).toBe(
      "Yes, and move the long run",
    );
  });
  it("names what is given up when nothing moves", () => {
    expect(yesWords(verdict({ lost: [piece("Shop hours", "lost")] }))).toBe("Yes, without shop hours");
  });
  it("names the days when nothing else changes", () => {
    expect(yesWords(verdict({}))).toBe("Yes, 15 to 17 Jan");
  });
  it("does not pretend a clash is fine", () => {
    expect(yesWords(verdict({ weeks: { pieces: [], clash: [piece("Wedding", "stays")] } }))).toBe("Yes anyway");
  });
});

describe("money", () => {
  it("says nothing when money has no part in the choice", () => {
    expect(moneyLine(null)).toBeNull();
  });
  it("admits when it can’t see a month", () => {
    expect(moneyLine({ kind: "unseen", month: "February" })).toBe("I can’t see February’s money yet.");
    expect(moneyDetail({ kind: "unseen", month: "February" })).toBeNull();
  });
  it("gives the usual need as a rounded range, not a figure to the rupee", () => {
    const m: Money = { kind: "tight", month: "January", left: 5600, usual: [3912, 12629], until: "2027-01-30" };
    expect(moneyLine(m)).toBe("January gets tight");
    expect(moneyDetail(m)).toBe("₹5,600 left until 30 Jan. You usually need ₹3,900 to ₹12,600.");
  });
});

describe("plain words", () => {
  it("says where a claim comes from, or that the person put it there", () => {
    expect(basisWords(undefined)).toBe("You put this here.");
    expect(basisWords({ kind: "mail", note: "IndiGo booking", on: "2026-12-12" })).toBe(
      "From your IndiGo booking, 12 Dec",
    );
    expect(basisWords({ kind: "said", note: "your sentence", on: "2026-12-12" })).toBe("From your sentence, 12 Dec");
  });
  it("keeps names as written mid-sentence", () => {
    expect(midSentence("Long run")).toBe("long run");
    expect(midSentence("IndiGo")).toBe("IndiGo");
    expect(midSentence("ATM")).toBe("ATM");
    expect(midSentence("Goa")).toBe("Goa");
    expect(midSentence("Dad’s 60th")).toBe("Dad’s 60th");
    expect(midSentence("IndiGo flight")).toBe("IndiGo flight");
  });
  it("says a missing day is missing", () => {
    expect(whenWords({ ...goa, when: null })).toBe("No day yet");
  });
  it("reads spans and rhythms", () => {
    expect(spanWords("2027-01-30", "2027-02-01")).toBe("30 Jan to 1 Feb");
    expect(ruleWords({ ...goa, when: { rule: { days: "-T-T---", from: "2026-12-21" } } })).toBe(
      "Tuesdays and Thursdays",
    );
    expect(ruleWords({ ...goa, when: { rule: { at: 31, from: "2026-12-21" } } })).toBe("The last day of each month");
  });
});
