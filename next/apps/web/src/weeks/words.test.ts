import type { Item, Money, Piece, Verdict } from "days";
import { describe, expect, it } from "vitest";
import {
  afterSum,
  basisWords,
  clashWords,
  headlineOf,
  midSentence,
  moneyDetail,
  moneyLine,
  ruleWords,
  signed,
  spanWords,
  tidyTitle,
  whenWords,
  yesWords,
} from "./words.ts";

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
    // Where it came from first, then the day: the source is the answer to "how do you know?".
    expect(basisWords({ kind: "mail", note: "IndiGo booking", on: "2026-12-12" })).toBe("IndiGo booking, 12 Dec");
    expect(basisWords({ kind: "said", note: "your sentence", on: "2026-12-12" })).toBe("Your words, 12 Dec");
    expect(basisWords({ kind: "said", note: "your answer", on: "2026-12-12" })).toBe("Your answer, 12 Dec");
  });
  it("never says a day twice, and says when a hand changed it", () => {
    expect(basisWords({ kind: "mail", note: "HDFC Bank, 15 Dec", on: "2026-12-15" })).toBe("HDFC Bank, 15 Dec");
    expect(basisWords({ kind: "mail", note: "SBI, 28 Nov: 2 months running", on: "2026-11-28" })).toBe(
      "SBI, 28 Nov: 2 months running",
    );
    expect(basisWords({ kind: "said", born: "mail", note: "HDFC Bank, 15 Dec", on: "2026-12-15" })).toBe(
      "HDFC Bank, 15 Dec. You changed it.",
    );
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

describe("names as a person would write them", () => {
  it("capitalises places it knows, anywhere", () => {
    expect(tidyTitle("Trip to coorg")).toBe("Trip to Coorg");
    expect(tidyTitle("Bros wedding jaipur")).toBe("Bros wedding Jaipur");
    expect(tidyTitle("Friend wedding in kochi")).toBe("Friend wedding in Kochi");
  });
  it("capitalises a name only after with, to or and", () => {
    expect(tidyTitle("Lunch with ravi")).toBe("Lunch with Ravi");
    expect(tidyTitle("Trip to coorg with meera and arjun")).toBe("Trip to Coorg with Meera and Arjun");
    expect(tidyTitle("Call ravi")).toBe("Call ravi");
  });
  it("leaves every other word as it was typed", () => {
    expect(tidyTitle("Trip to the hills")).toBe("Trip to the hills");
    expect(tidyTitle("Dinner with friends")).toBe("Dinner with friends");
    expect(tidyTitle("Coffee with mum")).toBe("Coffee with mum");
    expect(tidyTitle("IndiGo to GOA")).toBe("IndiGo to GOA");
    expect(tidyTitle("Marathon training")).toBe("Marathon training");
  });
});

describe("a clash says what a yes would make you miss", () => {
  const whole = (title: string, from: string, extra: Partial<Item> = {}): Piece => {
    const item: Item = { id: title, of: null, title, when: { from }, yes: true, ...extra };
    return { key: `${title}@${from}`, item, want: title, from, to: from, was: from, state: "stays" };
  };
  it("names a one-off plan and counts a repeating one", () => {
    const wedding = whole("Bros wedding Jaipur", "2027-02-06");
    const run = whole("Marathon training", "2027-02-07", { when: { rule: { days: "------S", from: "2026-12-17" } } });
    expect(clashWords([wedding, run])).toBe("You’d miss Bros wedding Jaipur and one Marathon training.");
    const run2 = { ...run, key: "run@2", from: "2027-02-14" };
    expect(clashWords([run, run2])).toBe("You’d miss Marathon training twice.");
  });
  it("names a one-off that belongs to a want as itself, not as “one” of something", () => {
    const kiln = whole("Kiln install", "2027-01-09", { of: "shop" });
    expect(clashWords([kiln])).toBe("You’d miss Kiln install.");
  });
  it("is the headline of a try that clashes, and the rules' own line otherwise", () => {
    const wedding = whole("Cousin’s wedding", "2027-01-23");
    expect(headlineOf(verdict({ headline: "x", weeks: { pieces: [], clash: [wedding] } }))).toBe(
      "You’d miss Cousin’s wedding.",
    );
    expect(headlineOf(verdict({ headline: "It fits. Nothing I know of has to move." }))).toBe(
      "It fits. Nothing I know of has to move.",
    );
  });
  it("stays short with many", () => {
    const many = ["Long walk with the dog", "Pottery class at the studio", "Dinner at the old place", "Gym"].map(
      (t, i) => whole(t, `2027-02-0${i + 1}`),
    );
    expect(clashWords(many)).toBe("You’d miss Long walk with the dog and 3 more.");
  });
});

describe("how it adds up, in words", () => {
  it("signs each part, and says what the sum means without repeating it", () => {
    expect(signed(61000)).toBe("+₹61,000");
    expect(signed(-1800)).toBe("−₹1,800");
    expect(afterSum({ kind: "no-usual", month: "January", left: 100 })).toBe("I don’t know what you usually need yet.");
    expect(afterSum({ kind: "short", short: 5000, on: "2027-01-08", what: "Card bill" })).toBe(
      "Card bill goes out on 8 Jan and the money isn’t there yet.",
    );
  });
});
