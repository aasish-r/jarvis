// CPU cost of field crypto for 200 tasks (3 encrypted columns each = 600 fields), measured inside
// workerd. Free plan caps CPU at 10 ms per request.
import { describe, expect, it } from "vitest";
import { decryptField, dekKeyId, encryptField, importDek } from "../src/crypto";
import { newDek } from "./helpers";

describe("perf: 200-task encrypt/decrypt", () => {
  it("measures encrypt and decrypt with performance.now()", async () => {
    const key = await importDek(newDek());
    const kid = dekKeyId("tasks");
    const tasks = Array.from({ length: 200 }, (_, i) => ({
      id: `t_${i}`,
      title: `Task number ${i}: pay the electricity bill and call the plumber`,
      notes: "Some notes ".repeat(10),
      amount: String(100_000 + i),
    }));
    const runs: { enc: number; dec: number }[] = [];
    for (let r = 0; r < 15; r++) {
      const t0 = performance.now();
      const stored = await Promise.all(
        tasks.map(async (t) => [
          await encryptField(key, kid, "tasks", t.id, "title", t.title),
          await encryptField(key, kid, "tasks", t.id, "notes", t.notes),
          await encryptField(key, kid, "tasks", t.id, "amountPaise", t.amount),
        ]),
      );
      const t1 = performance.now();
      const plain = await Promise.all(
        tasks.map(async (t, i) => [
          await decryptField(key, kid, "tasks", t.id, "title", stored[i]![0]!),
          await decryptField(key, kid, "tasks", t.id, "notes", stored[i]![1]!),
          await decryptField(key, kid, "tasks", t.id, "amountPaise", stored[i]![2]!),
        ]),
      );
      const t2 = performance.now();
      expect(plain[199]![0]).toBe(tasks[199]!.title);
      runs.push({ enc: t1 - t0, dec: t2 - t1 });
    }
    // Reported in FINDINGS.md. Printed so the number shows in the test log.
    const med = (xs: number[]) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)]!;
    const warm = runs.slice(1);
    console.log(
      "PERF 200 tasks x 3 fields (ms):",
      JSON.stringify({ first: runs[0], encMedian: med(warm.map((r) => r.enc)), decMedian: med(warm.map((r) => r.dec)),
        encMax: Math.max(...warm.map((r) => r.enc)), decMax: Math.max(...warm.map((r) => r.dec)) }),
    );
  });
});
