// AC4 instrumentation: wake records and latency percentiles.
import { runInDurableObject } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import { percentiles } from "../src/stats";
import { api, stub, uid } from "./helpers";

describe("percentiles", () => {
  it("uses nearest rank", () => {
    expect(percentiles([])).toEqual({ p50: null, p90: null, max: null, n: 0 });
    expect(percentiles([5])).toEqual({ p50: 5, p90: 5, max: 5, n: 1 });
    const v = Array.from({ length: 10 }, (_, i) => (i + 1) * 100).reverse();
    expect(percentiles(v)).toEqual({ p50: 500, p90: 900, max: 1000, n: 10 });
  });
});

describe("wake stats", () => {
  it("reports per-device latencies from wakeSentAt and missed wakes", async () => {
    const user = uid();
    const t0 = 1_765_800_000_000;
    // Three ready jobs with a known wakeSentAt; one has waited > 30 min with no grant.
    await runInDurableObject(stub(user), (_i, s) => {
      const ins = "INSERT INTO jobs (id, kind, categories, dueAt, status, attempts, createdAt, readyAt, wakeSentAt, grantedAt) VALUES (?,?,?,?,?,?,?,?,?,?)";
      s.storage.sql.exec(ins, "j1", "nightly-summary", '["tasks"]', t0, "done", 1, t0, t0, t0, t0 + 4000);
      s.storage.sql.exec(ins, "j2", "nightly-summary", '["tasks"]', t0, "done", 1, t0, t0, t0, t0 + 9000);
      s.storage.sql.exec(ins, "j3", "nightly-summary", '["tasks"]', t0, "ready", 0, t0, t0, t0, null);
    });
    for (const [jobId, push, grant, deviceId] of [
      ["j1", 1000, 3000, "pixel7-1"],
      ["j2", 2000, 8000, "pixel7-1"],
      ["j1", 500, 1500, "ext-1"],
    ] as const) {
      const r = await api(user, "POST", "/wake-stats", {
        deviceId, jobId, pushReceivedAt: t0 + push, grantSentAt: t0 + grant, deviceIdleState: "doze", networkType: "wifi",
      });
      expect(r.status).toBe(200);
      expect(r.body.wakeSentAt).toBe(t0);
    }
    const r = await api(user, "GET", "/wake-stats");
    expect(r.body.devices).toEqual(
      expect.arrayContaining([
        { deviceId: "pixel7-1", count: 2, pushLatencyMs: { p50: 1000, p90: 2000, max: 2000, n: 2 }, grantLatencyMs: { p50: 3000, p90: 8000, max: 8000, n: 2 } },
        { deviceId: "ext-1", count: 1, pushLatencyMs: { p50: 500, p90: 500, max: 500, n: 1 }, grantLatencyMs: { p50: 1500, p90: 1500, max: 1500, n: 1 } },
      ]),
    );
    expect(r.body.missedWakes).toEqual({ count: 1, jobIds: ["j3"] });
  });

  it("validates enums", async () => {
    const r = await api(uid(), "POST", "/wake-stats", { deviceId: "d", deviceIdleState: "asleep" });
    expect(r).toEqual({ status: 400, body: { error: "bad-deviceIdleState" } });
  });
});
