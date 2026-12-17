import type { Item, Piece } from "days";
import { layOut, plus } from "days";
import { describe, expect, it } from "vitest";
import { rangeFor } from "./cost.ts";
import { rows, WEEKEND } from "./layout.ts";

// A Thursday. The week starts Monday 14 Dec; its weekend is 19 and 20 Dec.
const today = "2026-12-17";
const range = rangeFor(today, 3);
const draw = (items: Item[]) => rows(layOut(items, range).pieces, range);
const want = (id: string, from: string, to = from, extra: Partial<Item> = {}): Item => ({
  id,
  of: null,
  title: id,
  hue: "teal",
  when: { from, to },
  yes: true,
  ...extra,
});
const weekendFr = (template: string) =>
  [...template.matchAll(/minmax\(0, ([\d.]+)fr\)/g)].slice(1).reduce((s, m) => s + Number(m[1]), 0);

describe("rows", () => {
  it("draws a weekend nobody has told us about as one dotted box: unknown, never free", () => {
    const [first] = draw([]);
    expect(first?.boxes).toEqual([expect.objectContaining({ kind: "empty", from: "2026-12-19", to: "2026-12-20" })]);
  });

  it("keeps a blank Saturday visible when only Sunday is taken", () => {
    const [first] = draw([want("race", "2026-12-20")]);
    const kinds = first?.boxes.map((b) => [b.kind, b.from]);
    expect(kinds).toContainEqual(["empty", "2026-12-19"]);
    expect(kinds).toContainEqual(["span", "2026-12-20"]);
  });

  it("puts two part-day pieces on one Saturday side by side, both named", () => {
    const part = (id: string, title: string): Item => ({ ...want(id, "2026-12-19"), title, hours: 2 });
    const [first] = draw([part("a", "Long run"), part("b", "Shop hours")]);
    const parts = first?.boxes.filter((b) => b.kind === "part") ?? [];
    expect(parts).toHaveLength(2);
    expect(new Set(parts.map((b) => b.col)).size).toBe(2);
    expect(parts.every((b) => b.named && b.lanes === 1)).toBe(true);
    expect(first?.boxes.some((b) => b.kind === "empty" && b.from === "2026-12-20")).toBe(true);
  });

  it("keeps the weekend the same width in every row, so the weekday columns line up", () => {
    const items = [
      want("trip", "2026-12-18", "2026-12-20"),
      { ...want("x", "2026-12-26"), hours: 1 },
      { ...want("y", "2026-12-26"), hours: 3, title: "A much longer name" },
    ];
    for (const r of draw(items)) expect(weekendFr(r.template)).toBeCloseTo(WEEKEND, 2);
  });

  it("splits a span across the weeks it touches, with open ends and its own id in each", () => {
    const [a, b] = draw([want("trip", "2026-12-19", "2026-12-22")]);
    const sa = a?.boxes.find((x) => x.kind === "span");
    const sb = b?.boxes.find((x) => x.kind === "span");
    expect(sa).toMatchObject({ from: "2026-12-19", to: "2026-12-20", open: { start: false, end: true } });
    expect(sb).toMatchObject({ from: "2026-12-21", to: "2026-12-22", open: { start: true, end: false } });
    expect(sa?.id).not.toBe(sb?.id);
  });

  it("stacks two whole days that land on each other, so a clash is seen and not hidden", () => {
    const [first] = draw([want("a", "2026-12-19", "2026-12-20"), want("b", "2026-12-20")]);
    const spans = first?.boxes.filter((b) => b.kind === "span") ?? [];
    expect(spans.map((s) => s.lane).sort()).toEqual([0, 1]);
    expect(spans.every((s) => s.lanes === 2)).toBe(true);
  });

  it("does not draw lost pieces (they go to the sheet) or money that takes no time", () => {
    const pieces: Piece[] = [
      {
        key: "k@1",
        item: { ...want("k", "2026-12-15"), hours: 2 },
        want: "k",
        from: "2026-12-15",
        to: "2026-12-15",
        was: "2026-12-15",
        state: "lost",
      },
      {
        key: "p@1",
        item: { ...want("p", "2026-12-16"), hours: 0, amount: 5000 },
        want: "p",
        from: "2026-12-16",
        to: "2026-12-16",
        was: "2026-12-16",
        state: "stays",
      },
    ];
    const [first] = rows(pieces, range);
    expect(first?.boxes.filter((b) => b.kind !== "empty")).toEqual([]);
    // Money is not drawn, but its week holds it on its day, to list when the week is opened.
    expect(first?.money.map((p) => [p.item.id, p.from])).toEqual([["p", "2026-12-16"]]);
  });

  it("lists bills and pay in the week of their day, in day order", () => {
    const bill = { ...want("bill", "2026-12-24"), hours: 0, amount: -1800 };
    const pay = { ...want("pay", "2026-12-21"), hours: 0, amount: 61000 };
    const rent = { ...want("rent", "2026-12-16"), hours: 0, amount: -22000 };
    const [a, b] = draw([bill, pay, rent]);
    expect(a?.money.map((p) => p.item.id)).toEqual(["rent"]);
    expect(b?.money.map((p) => p.item.id)).toEqual(["pay", "bill"]);
  });

  it("says how many things stack on one day, so the row can grow to keep each readable", () => {
    // A plan Saturday to Monday, a trip being tried on the same weekend, and a run under them on Sunday.
    const piece = (id: string, from: string, to: string, hours?: number): Piece => ({
      key: `${id}@${from}`,
      item: { ...want(id, from, to), ...(hours ? { hours } : {}) },
      want: id,
      from,
      to,
      was: from,
      state: "stays",
    });
    const [first, second] = rows(
      [
        piece("wedding", "2026-12-19", "2026-12-21"),
        piece("trip", "2026-12-19", "2026-12-20"),
        piece("run", "2026-12-20", "2026-12-20", 2),
      ],
      range,
    );
    expect(first?.lanes).toBe(3);
    // The plan carries on into Monday: one lane there, its end and its start both open.
    expect(second?.lanes).toBe(1);
    expect(first?.boxes.find((b) => b.piece?.item.id === "wedding")?.open).toEqual({ start: false, end: true });
    expect(second?.boxes.find((b) => b.piece?.item.id === "wedding")?.open).toEqual({ start: true, end: false });
  });

  it("draws the unknown-day dot only where nothing is known", () => {
    const [first] = draw([{ ...want("run", "2026-12-15"), hours: 1 }, want("trip", "2026-12-18", "2026-12-19")]);
    expect(first?.busy).toEqual([false, true, false, false, true, true, false]);
  });

  it("marks today, and only in its own week", () => {
    const [a, b] = draw([]);
    expect(a?.today).toBe(3);
    expect(b?.today).toBe(-1);
  });

  it("gives the yes being tried one steady id, so it can glide from weekend to weekend", () => {
    const trip = want("goa", "2027-01-01", "2027-01-03", { yes: false });
    const r1 = rows(layOut([], range, trip).pieces, range, "goa");
    const moved = { ...trip, when: { from: plus("2027-01-01", -7), to: plus("2027-01-03", -7) } };
    const r2 = rows(layOut([], range, moved).pieces, range, "goa");
    const id = (rs: typeof r1) => rs.flatMap((r) => r.boxes).find((b) => b.piece?.item.id === "goa")?.id;
    expect(id(r1)).toBe("try:goa");
    expect(id(r2)).toBe("try:goa");
  });
});
