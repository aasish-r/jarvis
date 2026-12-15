import { expect, it } from "vitest";
import { PeopleRegistry, PiiSession, StreamRehydrator } from "../src/index.ts";
import { JOURNAL, SENTENCES, registry } from "./fixtures.ts";

it("cost: mask ~50 KB and rehydrate it, with a 1,000-alias registry", () => {
  const big = { ...registry, entities: [...registry.entities] };
  for (let i = 0; i < 1000; i++) big.entities.push({ id: `c_${i}`, kind: "person", aliases: [`Person${i} Surname${i}`] });
  const t0 = performance.now();
  const reg = new PeopleRegistry(big);
  const t1 = performance.now();
  const text = Array.from({ length: 50 }, () => [...SENTENCES, JOURNAL].join("\n")).join("\n").slice(0, 50_000);
  const s = new PiiSession(reg);
  const masked = s.mask(text);
  const t2 = performance.now();
  const r = new StreamRehydrator(s);
  let out = "";
  for (let i = 0; i < masked.length; i += 7) out += r.push(masked.slice(i, i + 7));
  out += r.flush();
  const t3 = performance.now();
  console.log(`perf registry_build_ms=${(t1 - t0).toFixed(1)} mask_50kb_ms=${(t2 - t1).toFixed(1)} stream_rehydrate_ms=${(t3 - t2).toFixed(1)} chars=${text.length}`);
  expect(out.length).toBeGreaterThan(0);
});
