// T8: the nightly-summary job goes through spikes/pii (mask, fail-closed, rehydrate). The canary task
// goes in; the captured Anthropic request contains no canary; the stored summary has real values
// restored; a content-free per-call record is kept. Also: no FCM sender means skip sending but still
// record wakeSentAt.
import { runDurableObjectAlarm, runInDurableObject } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import canaries from "../../contracts/canaries.json";
import type { UserVault } from "../src/vault";
import { api, mockOutbound, newDek, stub, uid } from "./helpers";

const HOUR = 3_600_000;
const NEVER_SEND = Object.values(canaries.never_send).flat();
const NAMES = [...canaries.pseudonymise.third_party_names, ...canaries.pseudonymise.individual_payee];

/** True when no canary appears, case-insensitively, or (for digit canaries) in digits-only form. */
function canaryFree(s: string): string[] {
  const lower = s.toLowerCase();
  const digits = s.replace(/\D/g, "");
  return [...NEVER_SEND, ...NAMES].filter((c) => {
    if (lower.includes(c.toLowerCase())) return true;
    const d = c.replace(/\D/g, "");
    return d.length >= 10 && d === c.replace(/[\s+]/g, "") && digits.includes(d);
  });
}

async function setup(llmText: string) {
  const user = uid();
  const dek = newDek();
  const t = canaries.sample_task;
  await api(user, "POST", "/tasks", { ...t, status: "open", dueAt: Date.now() - 60_000, grant: { keys: { tasks: dek } } });
  const calls = await mockOutbound(user, { llmText });
  const job = (await api(user, "POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: Date.now() + HOUR })).body;
  await runInDurableObject(stub(user), (_i, s) => {
    s.storage.sql.exec("UPDATE jobs SET dueAt = dueAt - ? WHERE status = 'scheduled'", HOUR + 1000);
  });
  expect(await runDurableObjectAlarm(stub(user))).toBe(true);
  return { user, dek, calls, job };
}

describe("nightly-summary through the PII layer", () => {
  it("sends no canary to Claude, restores real values in the stored summary, records counts only", async () => {
    const reply = "Pay [[P1|friend]] back via [[DOC:upi]] first, then sort out the double charge on [[DOC:card]] using [[DOC:pan]].";
    const { user, dek, calls, job } = await setup(reply);
    const g = await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "pixel7-1", keys: { tasks: dek } });
    expect(g.body).toEqual([{ id: job.id, status: "done", resultCode: "ok" }]);

    const llm = calls.filter((c) => c.url === "https://api.anthropic.com/v1/messages");
    expect(llm).toHaveLength(1);
    const sent = llm[0]!.body;
    expect(canaryFree(sent)).toEqual([]);
    const req = JSON.parse(sent);
    expect(req.model).toBe("claude-haiku-5-5");
    const prompt: string = req.messages[0].content;
    // Useful context survives; identifiers became typed placeholders.
    expect(prompt).toContain("Goa trip");
    for (const ph of ["[[P1|friend]]", "[[DOC:upi]]", "[[DOC:card]]", "[[DOC:pan]]", "[[DOC:phone]]"]) expect(prompt).toContain(ph);

    // Stored only as ciphertext; decrypts to the reply with real values restored.
    const dump = await api(user, "GET", "/debug/dump");
    expect(canaryFree(JSON.stringify(dump.body))).toEqual([]);
    const sums = await api(user, "POST", "/summaries/list", { grant: { keys: { tasks: dek } } });
    expect(sums.body[0].body).toBe(
      "Pay Rohan Iyer back via meera.k92@okhdfcbank first, then sort out the double charge on 4110739000499717 using BQKPR4821K.",
    );

    // One content-free per-call record.
    const rec = await api(user, "GET", "/llm-calls");
    expect(rec.body).toEqual([
      {
        id: expect.stringMatching(/^l_/),
        jobId: job.id,
        detectorHitsAfterMask: 0,
        unresolvedPlaceholders: 0,
        requestBytes: new TextEncoder().encode(sent).byteLength,
        latencyMs: expect.any(Number),
        createdAt: expect.any(Number),
      },
    ]);
    expect(dump.body.llm_calls).toHaveLength(1);
  });

  it("counts placeholders the model invented as unresolved", async () => {
    const { user, dek } = await setup("Ask [[P9]] and [[P1]] about [[DOC:aadhaar]].");
    await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "pixel7-1", keys: { tasks: dek } });
    const rec = await api(user, "GET", "/llm-calls");
    expect(rec.body[0]).toMatchObject({ detectorHitsAfterMask: 0, unresolvedPlaceholders: 2 });
    const sums = await api(user, "POST", "/summaries/list", { grant: { keys: { tasks: dek } } });
    expect(sums.body[0].body).toBe("Ask [[P9]] and Rohan Iyer about [[DOC:aadhaar]].");
  });

  it("an LLM error still leaves a per-call record and fails the job with llm-<status>", async () => {
    const user = uid();
    const dek = newDek();
    await api(user, "POST", "/tasks", { ...canaries.sample_task, status: "open", dueAt: 0, grant: { keys: { tasks: dek } } });
    await mockOutbound(user, { llmStatus: 529 });
    await api(user, "POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: Date.now() + HOUR });
    await runInDurableObject(stub(user), (_i, s) => {
      s.storage.sql.exec("UPDATE jobs SET dueAt = 0");
    });
    await runDurableObjectAlarm(stub(user));
    const g = await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "pixel7-1", keys: { tasks: dek } });
    expect(g.body[0]).toMatchObject({ status: "failed", resultCode: "llm-529" });
    const rec = await api(user, "GET", "/llm-calls");
    expect(rec.body[0]).toMatchObject({ detectorHitsAfterMask: 0, requestBytes: expect.any(Number) });
    expect(rec.body[0].requestBytes).toBeGreaterThan(0);
  });
});

describe("no FCM sender configured", () => {
  it("skips sending and still records wakeSentAt", async () => {
    const user = uid();
    await api(user, "POST", "/devices", { deviceId: "pixel7-1", platform: "android", role: "helper", fcmToken: "tok-pixel" });
    const calls = await mockOutbound(user);
    await runInDurableObject(stub(user), (inst: UserVault) => {
      (inst as unknown as { fcm: null }).fcm = null; // as if FCM_SERVICE_ACCOUNT were unset
    });
    await api(user, "POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: Date.now() + HOUR });
    await runInDurableObject(stub(user), (_i, s) => {
      s.storage.sql.exec("UPDATE jobs SET dueAt = dueAt - ?", HOUR + 1000);
    });
    expect(await runDurableObjectAlarm(stub(user))).toBe(true);
    expect(calls).toHaveLength(0);
    const jobs = (await api(user, "GET", "/jobs")).body;
    expect(jobs[0]).toMatchObject({ status: "ready", wakeSentAt: expect.any(Number) });
  });
});
