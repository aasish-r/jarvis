import { describe, expect, it } from "vitest";
import { accept, type Item, layOut, roomIn, sample, tryYes } from "../src/index.ts";
import { goa, meera, range } from "./meera.ts";

const where = (ps: { item: Item; was: string; from: string }[]) => ps.map((p) => [p.item.title, p.was, p.from]);

describe("trying a yes", () => {
  it("moves the long run and takes the shop hours on the Goa weekend", () => {
    const v = tryYes(meera, goa("2027-01-15", "2027-01-17", { amount: undefined }), range);
    expect(where(v.moved)).toEqual([["Long run", "2027-01-16", "2027-01-13"]]);
    expect(where(v.lost)).toEqual([["Shop hours", "2027-01-16", "2027-01-16"]]);
    expect(v.lost[0]?.by?.title).toBe("Goa");
    expect(v.headline).toBe("It fits. Long run on Wednesday; no place for Shop hours.");
  });
  it("names the whole-day plan already there", () => {
    const v = tryYes(meera, goa("2027-01-08", "2027-01-10"), range);
    expect(v.headline).toBe("That’s Kiln install.");
    expect(v.weeks.clash.map((p) => p.item.id)).toEqual(["kiln"]);
  });
  it("never calls a blank day free", () => {
    const v = tryYes([], goa("2027-01-15", "2027-01-17", { amount: undefined }), range);
    expect(v.headline).toBe("It fits. Nothing I know of has to move.");
  });
  it("says a moved piece goes to another day without naming a verb that has to agree", () => {
    const v = tryYes(meera, goa("2027-01-01", "2027-01-03", { amount: undefined }), range);
    expect(v.headline).toBe("It fits. Long run on Wednesday instead.");
  });
});

describe("a day holds about ten hours", () => {
  const pottery = (hours: number): Item => ({
    id: "class",
    of: null,
    title: "Pottery class",
    hours,
    when: { from: "2027-01-16" },
    yes: false,
  });
  it("lets a short part-day plan sit beside what is already there", () => {
    // 2.5 + 5 + 2 = 9.5 hours.
    expect(tryYes(meera, pottery(2), range).headline).toBe("It fits. Nothing I know of has to move.");
  });
  it("treats a day pushed past ten hours as a collision, and the further want gives way", () => {
    // 2.5 + 5 + 4 = 11.5. The shop opens after the race, so its hours give way first, and that is enough.
    const v = tryYes(meera, pottery(4), range);
    expect(where(v.lost)).toEqual([["Shop hours", "2027-01-16", "2027-01-16"]]);
    expect(v.moved).toEqual([]);
    expect(v.headline).toBe("It fits. No place for Shop hours.");
  });
  it("never moves a piece onto a day it would overfill", () => {
    const items: Item[] = [
      { id: "w", of: null, title: "Workshop", hours: 8, yes: true, when: { from: "2027-01-15" } },
      { id: "r", of: null, title: "Long run", hours: 2.5, flex: true, yes: true, when: { from: "2027-01-16" } },
    ];
    const wedding: Item = { id: "x", of: null, title: "Wedding", when: { from: "2027-01-16" }, yes: false };
    // Friday and Sunday are both one day away; Friday would hold 10.5 hours, so Sunday it is.
    expect(where(tryYes(items, wedding, range).moved)).toEqual([["Long run", "2027-01-16", "2027-01-17"]]);
  });
});

describe("when two pieces want the same day", () => {
  const week = (raceDate: string, showDate: string): Item[] => [
    { id: "race", of: null, title: "Race", when: { from: raceDate }, yes: true },
    { id: "show", of: null, title: "Show", when: { from: showDate }, yes: true },
    { id: "conf", of: null, title: "Conference", when: { from: "2027-01-11", to: "2027-01-14" }, yes: true },
    { id: "desk", of: null, title: "Desk day", hours: 7, yes: true, when: { from: "2027-01-15" } },
    { id: "train", of: "race", title: "Training", hours: 2, flex: true, yes: true, when: { from: "2027-01-16" } },
    { id: "glaze", of: "show", title: "Glazing", hours: 2, flex: true, yes: true, when: { from: "2027-01-17" } },
  ];
  const trip: Item = {
    id: "trip",
    of: null,
    title: "Trip",
    when: { from: "2027-01-16", to: "2027-01-17" },
    yes: false,
  };
  it("gives the one open day to the want whose date is nearest", () => {
    const v = tryYes(week("2027-01-24", "2027-03-01"), trip, range);
    expect(where(v.moved)).toEqual([["Training", "2027-01-16", "2027-01-15"]]);
    expect(where(v.lost)).toEqual([["Glazing", "2027-01-17", "2027-01-17"]]);
    const w = tryYes(week("2027-03-01", "2027-01-24"), trip, range);
    expect(where(w.moved)).toEqual([["Glazing", "2027-01-17", "2027-01-15"]]);
    expect(where(w.lost)).toEqual([["Training", "2027-01-16", "2027-01-16"]]);
  });
  it("keeps a Sunday piece inside its own Monday-to-Sunday week, even when next Monday is open", () => {
    const items: Item[] = [
      { id: "conf", of: null, title: "Conference", when: { from: "2027-01-11", to: "2027-01-16" }, yes: true },
      { id: "swim", of: null, title: "Swim", hours: 1, flex: true, yes: true, when: { from: "2027-01-17" } },
    ];
    const v = tryYes(items, { id: "t", of: null, title: "Trip", when: { from: "2027-01-17" }, yes: false }, range);
    expect(where(v.lost)).toEqual([["Swim", "2027-01-17", "2027-01-17"]]);
  });
});

describe("rhythms a number of times a week", () => {
  const runs: Item[] = [
    { id: "race", of: null, title: "Half marathon", when: { from: "2027-02-21" }, yes: true },
    { id: "runs", of: "race", title: "Run", hours: 1, yes: true, when: { rule: { n: 3, from: "2027-01-04" } } },
  ];
  it("has no days of its own, so nothing moves for it", () => {
    expect(layOut(runs, range).pieces.filter((p) => p.item.id === "runs")).toEqual([]);
  });
  it("says nothing while the week still has room", () => {
    const v = tryYes(runs, goa("2027-01-14", "2027-01-17", { amount: undefined }), range);
    expect(v.squeezed).toEqual([]);
    expect(v.headline).toBe("It fits. Nothing I know of has to move.");
  });
  it("says how much room is left when a try leaves fewer open days than it needs", () => {
    const v = tryYes(runs, goa("2027-01-12", "2027-01-17", { amount: undefined }), range);
    expect(v.squeezed?.map((s) => [s.item.id, s.week, s.room])).toEqual([["runs", "2027-01-11", 1]]);
    expect(v.headline).toBe("It fits. That week has room for Run once.");
  });
  it("can say the room for every week at any time", () => {
    const weeks = roomIn(runs, { today: "2027-01-04", from: "2027-01-04", to: "2027-01-17" });
    expect(weeks.map((w) => [w.week, w.room])).toEqual([
      ["2027-01-04", 7],
      ["2027-01-11", 7],
    ]);
  });
});

describe("a project's date is a try too", () => {
  const shop = meera.find((i) => i.id === "shop") as Item;
  it("an earlier date gives up the pieces after it", () => {
    const v = tryYes(meera, { ...shop, when: { from: "2027-02-14" } }, range);
    expect(v.givesUp?.map((p) => p.key)).toEqual(["sat@2027-02-20", "sat@2027-02-27"]);
    expect(v.gains).toEqual([]);
    expect(v.headline).toBe("It fits. 2 fewer Saturdays for Shop hours.");
  });
  it("a later date gains them", () => {
    const v = tryYes(meera, { ...shop, when: { from: "2027-03-07" } }, range);
    expect(v.gains?.map((p) => p.key)).toEqual(["sat@2027-03-06"]);
    expect(v.headline).toBe("It fits. 1 more Saturday for Shop hours.");
  });
  it("a date already taken is a clash", () => {
    expect(tryYes(meera, { ...shop, when: { from: "2027-02-21" } }, range).headline).toBe("That’s Half marathon.");
  });
  it("keeping it moves the want in place, and its pieces follow", () => {
    const after = accept(meera, tryYes(meera, { ...shop, when: { from: "2027-02-14" } }, range));
    expect(after.map((i) => i.id)).toEqual(meera.map((i) => i.id));
    expect(layOut(after, range).pieces.some((p) => p.key === "sat@2027-02-20")).toBe(false);
  });
});

describe("keeping a yes", () => {
  it("writes the move and the loss into the rules, and the weeks then agree with the try", () => {
    const v = tryYes(meera, goa("2027-01-15", "2027-01-17"), range);
    const after = accept(meera, v);
    const seen = layOut(after, range).pieces;
    expect(seen.find((p) => p.key === "long@2027-01-16")?.from).toBe("2027-01-13");
    expect(seen.some((p) => p.key === "sat@2027-01-16")).toBe(false);
    expect(after.find((i) => i.id === "goa")?.yes).toBe(true);
    expect(meera.find((i) => i.id === "sat")?.when).toEqual({ rule: { days: "-----S-", from: "2027-01-16" } });
  });
  it("writes down that a booking is paid the day it is kept", () => {
    const v = tryYes(meera, goa("2027-01-15", "2027-01-17"), range);
    expect(v.pays).toBe("2026-12-17");
    expect(accept(meera, v).find((i) => i.id === "goa")?.pay).toBe("2026-12-17");
    const told = tryYes(meera, goa("2027-01-15", "2027-01-17", { pay: "2027-01-02" }), range);
    expect(told.pays).toBeUndefined();
  });
  it("gives a dated piece with no place no day, rather than a wrong one", () => {
    const items: Item[] = [
      { id: "tea", of: null, title: "Tea with Ravi", hours: 2, yes: true, when: { from: "2027-01-16" } },
    ];
    const v = tryYes(items, goa("2027-01-15", "2027-01-17"), range);
    expect(accept(items, v).find((i) => i.id === "tea")?.when).toBeNull();
  });
});

describe("the sample week", () => {
  it("always moves one thing and takes another on the suggested weekend, whatever today is", () => {
    for (const today of ["2026-12-17", "2026-12-20", "2027-01-01", "2027-02-27", "2028-02-29"]) {
      const s = sample(today);
      const sat = s.bestSaturday;
      const from = new Date(Date.parse(`${sat}T00:00Z`) - 864e5).toISOString().slice(0, 10);
      const to = new Date(Date.parse(`${sat}T00:00Z`) + 864e5).toISOString().slice(0, 10);
      const r = { today, from: today, to: "2030-01-01" };
      const v = tryYes(s.items, { ...s.yes, when: { from, to } }, r);
      expect([today, v.moved.length, v.lost.length, v.weeks.clash.length]).toEqual([today, 1, 1, 0]);
    }
  });
});
