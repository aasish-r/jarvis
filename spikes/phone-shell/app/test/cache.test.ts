// The encrypted cache and the on-device tools, against the generator's ground truth.
import { describe, expect, it } from "vitest";
import { countCanaries } from "../src/canary.ts";
import { loadedCache } from "./helpers.ts";

const rupees = (p: number) => (p / 100).toFixed(2);

describe("encrypted local cache", () => {
  it("holds the one-year dataset with no canary in any stored value (ciphertext at rest)", async () => {
    const { cache, seed } = await loadedCache();
    expect(cache.count("transactions")).toBe(5000);
    expect(cache.count("focus_sessions")).toBe(1000);
    expect(cache.count("tasks")).toBe(2000);
    for (const t of ["transactions", "focus_sessions", "tasks", "keys", "meta"]) {
      const rows = cache.db.selectObjects(`SELECT * FROM ${t}`);
      expect(countCanaries(JSON.stringify(rows))).toBe(0);
    }
    // Content columns are f1. ciphertexts under the row's own record key.
    const r = cache.db.selectObject("SELECT * FROM transactions LIMIT 1")!;
    for (const c of ["merchant", "category", "amount"]) expect(String(r[c])).toMatch(new RegExp(`^f1\\.rk:transactions:${r.id}:1\\.`));
    expect(String(r.rk)).toMatch(/^w1\.dek:finance:1\./);
    expect(seed.meta.counts.transactions).toBe(5000);
  });

  it("spending(food, this year) decrypts only what it needs and matches ground truth", async () => {
    const { cache, expected } = await loadedCache();
    const cold = await cache.spending({ category: "food", from: expected.yearFrom, to: expected.today });
    expect((cold.result as any).total).toBe(rupees(expected.spendThisYearPaise.food!));
    expect(cold.stats.rows).toBe(expected.txThisYear);
    // every row's category, plus amount+merchant of the food rows only
    const food = (cold.result as any).transactions as number;
    expect(cold.stats.decrypts).toBe(expected.txThisYear + 2 * food);
    expect(cold.stats.unwraps).toBe(expected.txThisYear);
    const warm = await cache.spending({ category: "food", from: expected.yearFrom, to: expected.today });
    expect(warm.stats.decrypts).toBe(0);
    expect((warm.result as any).total).toBe(rupees(expected.spendThisYearPaise.food!));
  });

  it("spending(all) gives every category", async () => {
    const { cache, expected } = await loadedCache();
    const r = (await cache.spending({ category: "all", from: expected.yearFrom, to: expected.today })).result as any;
    for (const [c, p] of Object.entries(expected.spendThisYearPaise)) expect(r.byCategory[c]).toBe(rupees(p));
  });

  it("focus_sessions(today) uses plaintext times and decrypts only today's titles", async () => {
    const { cache, expected } = await loadedCache();
    const r = await cache.focusSessions({ from: expected.today, to: expected.today });
    expect((r.result as any).totalMinutes).toBe(expected.focusTodayMinutes);
    expect((r.result as any).sessions).toBe(expected.focusTodaySessions);
    expect(r.stats.decrypts).toBe(expected.focusTodaySessions);
  });

  it("tasks(open) counts from metadata and decrypts only the page shown", async () => {
    const { cache, expected } = await loadedCache();
    const r = await cache.tasks({ status: "open", limit: 10 });
    expect((r.result as any).total).toBe(expected.openTasks);
    expect((r.result as any).shown).toHaveLength(10);
    expect(r.stats.rows).toBe(10);
    // Plaintext tool output does carry canaries: the masking step has real work to do.
    const all = await cache.tasks({ status: "open", limit: 50 });
    expect(countCanaries(JSON.stringify(all.result))).toBeGreaterThan(0);
  });

  it("rejects unknown categories and statuses without touching rows", async () => {
    const { cache } = await loadedCache();
    expect(((await cache.spending({ category: "crypto", from: "2026-01-01", to: "2026-12-16" })).result as any).error).toBe("unknown category");
    expect(((await cache.tasks({ status: "deleted" })).result as any).error).toBe("unknown status");
  });
});

describe("device-local index", () => {
  it("answers spending from one encrypted blob after a one-off build, with the same totals", async () => {
    const { cache, expected } = await loadedCache();
    const built = await cache.buildIndex();
    expect(built.rows).toBe(5000);
    const blob = String(cache.db.selectValue("SELECT blob FROM local_index"));
    expect(blob).toMatch(/^f1\.idx:local:1\./);
    expect(countCanaries(blob)).toBe(0);
    expect(String(cache.db.selectValue("SELECT wrapped FROM keys WHERE key_id = 'idx:local:1'"))).toMatch(/^w1\.amk:amk:1\./);
    cache.dropCaches(); // cold: index must be loaded and decrypted again
    const r = await cache.spending({ category: "food", from: expected.yearFrom, to: expected.today });
    expect(r.stats.indexed).toBe(true);
    expect(r.stats.decrypts).toBe(1);
    expect(r.stats.unwraps).toBe(0);
    expect((r.result as any).total).toBe(rupees(expected.spendThisYearPaise.food!));
    const all = (await cache.spending({ category: "all", from: expected.yearFrom, to: expected.today })).result as any;
    for (const [c, p] of Object.entries(expected.spendThisYearPaise)) expect(all.byCategory[c]).toBe(rupees(p));
  });
});
