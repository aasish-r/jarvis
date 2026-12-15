// T10: the hourly wake probe. The cron queues one probe per hour; a tasks grant finishes it with no LLM call.
import { createScheduledController, env } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import worker from "../src/index";
import { api, mockOutbound, newDek } from "./helpers";

describe("wake probe", () => {
  it("cron queues one probe per hour for PROBE_USER_ID, coalesced", async () => {
    const user = `probe-${crypto.randomUUID().slice(0, 8)}`;
    const e = { ...env, PROBE_USER_ID: user } as typeof env;
    const t = Date.parse("2026-12-15T10:17:00Z");
    await worker.scheduled!(createScheduledController({ scheduledTime: t, cron: "17 * * * *" }), e);
    await worker.scheduled!(createScheduledController({ scheduledTime: t + 5_000, cron: "17 * * * *" }), e);
    const jobs = (await api(user, "GET", "/jobs")).body as { kind: string; status: string }[];
    expect(jobs.filter((j) => j.kind === "wake-probe")).toHaveLength(1);
  });

  it("a tasks grant finishes a probe without calling Claude", async () => {
    const user = `probe-${crypto.randomUUID().slice(0, 8)}`;
    const calls = await mockOutbound(user);
    const now = Date.now();
    const j = (await api(user, "POST", "/jobs", {
      kind: "wake-probe", categories: ["tasks"], dueAt: now - 1000, notAfter: now + 3_600_000, coalesceKey: `wake-probe:${now}`,
    })).body as { id: string };
    await api(user, "GET", "/jobs/ready");
    const g = await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "d1", keys: { tasks: newDek() } });
    expect(g.status).toBe(200);
    const row = ((await api(user, "GET", "/jobs")).body as { id: string; status: string; resultCode: string }[]).find((x) => x.id === j.id);
    expect(row?.status).toBe("done");
    expect(row?.resultCode).toBe("ok");
    expect(((await api(user, "GET", "/llm-calls")).body as unknown[]).length).toBe(0);
    expect(calls.some((c) => c.url.includes("anthropic"))).toBe(false);
  });
});
