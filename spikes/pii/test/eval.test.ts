import { expect, it } from "vitest";
import { PeopleRegistry, detect, resolveOverlaps } from "../src/index.ts";
import { registry } from "./fixtures.ts";
import { HELDOUT, SAMPLE } from "./sample.ts";

for (const [label, SET, minRecall] of [["tuned", SAMPLE, 0.9], ["held-out", HELDOUT, 0]] as const)
it(`detector precision/recall on the ${label} sample`, () => {
  const reg = new PeopleRegistry(registry);
  const stats = new Map<string, { tp: number; fp: number; fn: number }>();
  const st = (t: string) => stats.get(t) ?? (stats.set(t, { tp: 0, fp: 0, fn: 0 }), stats.get(t)!);
  const misses: string[] = [];
  for (const [i, [text, expected]] of SET.entries()) {
    // Same overlap rule as PiiSession.mask: a never-send span beats a name inside it.
    const spans = resolveOverlaps(
      [...detect(text), ...reg.find(text).map((h) => ({ ...h, type: "name", value: text.slice(h.start, h.end) }))],
      (s) => (s.type === "name" ? 0 : 100),
    );
    const got = spans.map((d) => [d.type, d.value] as [string, string]);
    const key = (x: [string, string]) => `${x[0]}|${x[1]}`;
    const exp = new Set(expected.map(key));
    for (const g of got) {
      if (exp.has(key(g))) st(g[0]).tp++;
      else (st(g[0]).fp++, misses.push(`line ${i + 1}: FP ${g[0]}`));
    }
    const gotKeys = new Set(got.map(key));
    for (const e of expected) if (!gotKeys.has(key(e))) (st(e[0]).fn++, misses.push(`line ${i + 1}: FN ${e[0]}`));
  }
  const rows = [...stats].sort().map(([t, s]) => {
    const p = s.tp + s.fp ? s.tp / (s.tp + s.fp) : 1;
    const r = s.tp + s.fn ? s.tp / (s.tp + s.fn) : 1;
    return `| ${t} | ${s.tp} | ${s.fp} | ${s.fn} | ${p.toFixed(2)} | ${r.toFixed(2)} |`;
  });
  const all = [...stats.values()].reduce((a, s) => ({ tp: a.tp + s.tp, fp: a.fp + s.fp, fn: a.fn + s.fn }), { tp: 0, fp: 0, fn: 0 });
  // Synthetic sample only: printing it is safe and feeds FINDINGS.md.
  console.log(
    [`${label} lines=${SET.length}`, "| type | TP | FP | FN | precision | recall |", "| --- | --- | --- | --- | --- | --- |", ...rows,
      `| **all** | ${all.tp} | ${all.fp} | ${all.fn} | ${(all.tp / (all.tp + all.fp)).toFixed(2)} | ${(all.tp / (all.tp + all.fn)).toFixed(2)} |`,
      ...misses].join("\n"),
  );
  if (label === "tuned") expect(SET.length).toBeGreaterThanOrEqual(40);
  expect(all.tp / (all.tp + all.fn)).toBeGreaterThanOrEqual(minRecall);
});
