// AC5 backlog half: jobs wait for a device grant; grants run only covered categories, are
// idempotent and drop keys; expiry; one wake push per helper device.
import { env, runDurableObjectAlarm, runInDurableObject } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import canaries from "../../contracts/canaries.json";
import { b64uDecode } from "../src/crypto";
import type { UserVault } from "../src/vault";
import { api, keyStoreSize, mockOutbound, newDek, stub, uid } from "./helpers";

async function seed(user: string, dek: string) {
  const t = canaries.sample_task;
  await api(user, "POST", "/tasks", { ...t, status: "open", dueAt: Date.now() - 60_000, grant: { keys: { tasks: dek } } });
}

const HOUR = 3_600_000;

/** Creates a job due in an hour (so miniflare's real alarm does not fire mid-test); fireAlarm() makes it due. */
async function dueJob(user: string, extra: Record<string, unknown> = {}) {
  const r = await api(user, "POST", "/jobs", {
    kind: "nightly-summary", categories: ["tasks"], dueAt: Date.now() + HOUR, notAfter: Date.now() + 10 * HOUR,
    coalesceKey: `nightly-summary:${crypto.randomUUID()}`, ...extra,
  });
  expect(r.status).toBe(200);
  return r.body as { id: string; status: string };
}

/** Moves every scheduled job an hour earlier (now due, order kept), then runs the alarm. */
async function fireAlarm(user: string) {
  await runInDurableObject(stub(user), (_i, s) => {
    s.storage.sql.exec("UPDATE jobs SET dueAt = dueAt - ? WHERE status = 'scheduled'", HOUR + 1000);
  });
  expect(await runDurableObjectAlarm(stub(user))).toBe(true);
}

async function waitFor(fn: () => Promise<boolean>, ms = 3000) {
  const end = Date.now() + ms;
  while (!(await fn())) {
    if (Date.now() > end) throw new Error("timeout");
    await new Promise((r) => setTimeout(r, 20));
  }
}

const jobStatus = async (user: string, id: string) =>
  ((await api(user, "GET", "/jobs")).body as any[]).find((j) => j.id === id)?.status;

describe("job creation and alarm", () => {
  it("creates a content-free job and coalesces a pending duplicate", async () => {
    const user = uid();
    const body = { kind: "nightly-summary", categories: ["tasks"], dueAt: Date.now() + 3_600_000, notAfter: 0, coalesceKey: "nightly-summary:2026-12-15" };
    const a = await api(user, "POST", "/jobs", body);
    const b = await api(user, "POST", "/jobs", body);
    expect(a.body.status).toBe("scheduled");
    expect(b.body.id).toBe(a.body.id);
    const dump = await api(user, "GET", "/debug/dump");
    expect(dump.body.jobs).toHaveLength(1);
  });

  it("keeps one alarm at the earliest dueAt", async () => {
    const user = uid();
    const now = Date.now();
    await api(user, "POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: now + 3_600_000 });
    await api(user, "POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: now + 600_000 });
    await api(user, "POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: now + 7_200_000 });
    const alarm = await runInDurableObject(stub(user), (_i, s) => s.storage.getAlarm());
    expect(alarm).toBe(now + 600_000);
  });

  it("with no helper online, a due job becomes ready and stays ready", async () => {
    const user = uid();
    const calls = await mockOutbound(user);
    const job = await dueJob(user);
    await fireAlarm(user);
    const ready = await api(user, "GET", "/jobs/ready");
    expect(ready.body).toEqual([{ id: job.id, kind: "nightly-summary", categories: ["tasks"], dueAt: expect.any(Number) }]);
    expect(calls).toHaveLength(0); // nobody to wake
    // Still ready later; nothing runs without a grant.
    await dueJob(user);
    await fireAlarm(user);
    expect(await jobStatus(user, job.id)).toBe("ready");
  });

  it("the alarm sends exactly one content-free wake push per helper device", async () => {
    const user = uid();
    await api(user, "POST", "/devices", { deviceId: "pixel7-1", platform: "android", role: "helper", fcmToken: "tok-pixel" });
    await api(user, "POST", "/devices", { deviceId: "ext-1", platform: "chrome-extension", role: "helper", fcmToken: "tok-ext" });
    await api(user, "POST", "/devices", { deviceId: "ext-2", platform: "chrome-extension", role: "helper" }); // no token
    await api(user, "POST", "/devices", { deviceId: "web-1", platform: "web", role: "interactive", fcmToken: "tok-web" });
    const calls = await mockOutbound(user);
    await dueJob(user);
    await dueJob(user); // two jobs due in the same alarm: still one push per device
    await fireAlarm(user);

    const oauth = calls.filter((c) => c.url === "https://oauth2.googleapis.com/token");
    const sends = calls.filter((c) => c.url.startsWith("https://fcm.googleapis.com/"));
    expect(oauth).toHaveLength(1);
    expect(sends).toHaveLength(2);
    for (const s of sends) {
      expect(s.url).toBe("https://fcm.googleapis.com/v1/projects/jarvis-spike-test/messages:send");
      expect((s.init?.headers as Record<string, string>).authorization).toBe("Bearer ya29.test");
      const msg = JSON.parse(s.body).message;
      expect(Object.keys(msg).sort()).toEqual(["android", "data", "token"]);
      expect(msg.data).toEqual({ type: "jobs-ready" });
      expect(msg.android).toEqual({ priority: "high" });
    }
    expect(sends.map((s) => JSON.parse(s.body).message.token).sort()).toEqual(["tok-ext", "tok-pixel"]);

    // The service-account JWT is RS256, signed by the configured key, with the FCM scope.
    const assertion = new URLSearchParams(oauth[0]!.body).get("assertion")!;
    const [h, p, sig] = assertion.split(".");
    expect(JSON.parse(new TextDecoder().decode(b64uDecode(h!)))).toEqual({ alg: "RS256", typ: "JWT" });
    const claims = JSON.parse(new TextDecoder().decode(b64uDecode(p!)));
    expect(claims).toMatchObject({
      iss: "fcm-sender@jarvis-spike-test.iam.gserviceaccount.com",
      scope: "https://www.googleapis.com/auth/firebase.messaging",
      aud: "https://oauth2.googleapis.com/token",
    });
    expect(claims.exp - claims.iat).toBe(3600);
    const pub = await crypto.subtle.importKey("jwk", JSON.parse(env.TEST_FCM_PUBLIC_JWK), { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
    expect(await crypto.subtle.verify("RSASSA-PKCS1-v1_5", pub, b64uDecode(sig!), new TextEncoder().encode(`${h}.${p}`))).toBe(true);

    const jobs = await api(user, "GET", "/jobs");
    for (const j of jobs.body) expect(j.wakeSentAt).toEqual(expect.any(Number));

    // A later alarm with nothing newly due sends nothing more.
    await api(user, "POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: Date.now() + 5 * HOUR });
    expect(await runDurableObjectAlarm(stub(user))).toBe(true);
    expect(calls.filter((c) => c.url.startsWith("https://fcm.googleapis.com/"))).toHaveLength(2);
  });

  it("an expired job ends expired", async () => {
    const user = uid();
    await mockOutbound(user);
    const job = await dueJob(user, { notAfter: Date.now() - 1 });
    // The alarm is set to notAfter + 1 (already past), so miniflare fires it for real.
    await waitFor(async () => (await jobStatus(user, job.id)) === "expired");
    expect((await api(user, "GET", "/jobs/ready")).body).toEqual([]);
    const g = await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "pixel7-1", keys: { tasks: newDek() } });
    expect(g.body).toEqual([]);
  });

  it("a ready job that passes notAfter before any grant ends expired", async () => {
    const user = uid();
    await mockOutbound(user);
    const job = await dueJob(user, { dueAt: Date.now() - 1000, notAfter: Date.now() + 300 });
    // Real alarms: one now (job becomes ready), one at notAfter + 1 (job expires).
    await waitFor(async () => (await jobStatus(user, job.id)) === "ready");
    await waitFor(async () => (await jobStatus(user, job.id)) === "expired");
  });
});

describe("grants", () => {
  it("finance-only grant leaves a tasks job ready; tasks grant runs it to done; repeat changes nothing; keys dropped", async () => {
    const user = uid();
    const dek = newDek();
    await seed(user, dek);
    const calls = await mockOutbound(user, { llmText: "Pay back the trip money today." });
    const job = await dueJob(user);
    await fireAlarm(user);

    // Wrong category: nothing runs.
    const g1 = await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "pixel7-1", keys: { finance: newDek() } });
    expect(g1).toEqual({ status: 200, body: [] });
    expect((await api(user, "GET", "/jobs/ready")).body.map((j: any) => j.id)).toEqual([job.id]);
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });

    // Prove the hook sees keys while a grant runs, and none afterwards.
    let during: { grants: number; keys: number } | undefined;
    await runInDurableObject(stub(user), (inst: UserVault) => {
      const real = inst.summarizer;
      inst.summarizer = async (tasks, deps) => {
        during = inst.keyStoreSizeForTest();
        return real(tasks, deps);
      };
    });

    const grantId = crypto.randomUUID();
    const g2 = await api(user, "POST", "/jobs/grant", { grantId, deviceId: "pixel7-1", keys: { tasks: dek } });
    expect(g2).toEqual({ status: 200, body: [{ id: job.id, status: "done", resultCode: "ok" }] });
    expect(during).toEqual({ grants: 1, keys: 1 });
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });

    // Exactly one Claude call, to the right model, with the decrypted tasks.
    const llm = calls.filter((c) => c.url === "https://api.anthropic.com/v1/messages");
    expect(llm).toHaveLength(1);
    const req = JSON.parse(llm[0]!.body);
    expect(req.model).toBe("claude-haiku-5-5");
    expect((llm[0]!.init?.headers as Record<string, string>)["x-api-key"]).toBe("test-anthropic-key");
    expect(req.messages[0].content).toContain("Goa trip"); // PII layer is T8's job, not this one

    // The summary is stored encrypted and readable with the key.
    const dump = await api(user, "GET", "/debug/dump");
    expect(dump.body.summaries).toHaveLength(1);
    expect(dump.body.summaries[0].body).toMatch(/^f1\.dek:tasks:1\./);
    expect(JSON.stringify(dump.body)).not.toContain("Pay back the trip money");
    const sums = await api(user, "POST", "/summaries/list", { grant: { keys: { tasks: dek } } });
    expect(sums.body).toEqual([expect.objectContaining({ jobId: job.id, body: "Pay back the trip money today." })]);

    const jobs = await api(user, "GET", "/jobs");
    expect(jobs.body[0]).toMatchObject({ status: "done", attempts: 1, resultCode: "ok", doneAt: expect.any(Number) });

    // Repeat grant: same answer, no new work.
    const before = JSON.stringify((await api(user, "GET", "/debug/dump")).body);
    const g3 = await api(user, "POST", "/jobs/grant", { grantId, deviceId: "pixel7-1", keys: { tasks: dek } });
    expect(g3.body).toEqual(g2.body);
    expect(JSON.stringify((await api(user, "GET", "/debug/dump")).body)).toBe(before);
    expect(calls.filter((c) => c.url === "https://api.anthropic.com/v1/messages")).toHaveLength(1);

    // New grant with nothing ready: [] and nothing changes except the grant record.
    const g4 = await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "pixel7-1", keys: { tasks: dek } });
    expect(g4.body).toEqual([]);
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
  });

  it("runs only jobs whose categories are all granted, in dueAt order", async () => {
    const user = uid();
    const dek = newDek();
    await seed(user, dek);
    await mockOutbound(user);
    const now = Date.now();
    const both = await dueJob(user, { categories: ["tasks", "finance"], dueAt: now + HOUR - 5000 });
    const late = await dueJob(user, { dueAt: now + HOUR - 1000 });
    const early = await dueJob(user, { dueAt: now + HOUR - 3000 });
    await fireAlarm(user);
    const g = await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "ext-1", keys: { tasks: dek } });
    expect(g.body.map((r: any) => r.id)).toEqual([early.id, late.id]);
    expect((await api(user, "GET", "/jobs/ready")).body.map((j: any) => j.id)).toEqual([both.id]);
  });

  it("records an LLM failure as failed with a resultCode and still drops keys", async () => {
    const user = uid();
    const dek = newDek();
    await seed(user, dek);
    await mockOutbound(user, { llmStatus: 529 });
    const job = await dueJob(user);
    await fireAlarm(user);
    const g = await api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "pixel7-1", keys: { tasks: dek } });
    expect(g.body).toEqual([{ id: job.id, status: "failed", resultCode: "llm-529" }]);
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
  });

  it("a malformed key releases the jobs and forgets the grant, so the device can retry", async () => {
    const user = uid();
    const dek = newDek();
    await seed(user, dek);
    await mockOutbound(user);
    const job = await dueJob(user);
    await fireAlarm(user);
    const grantId = crypto.randomUUID();
    const bad = await api(user, "POST", "/jobs/grant", { grantId, deviceId: "pixel7-1", keys: { tasks: "c2hvcnQ" } });
    expect(bad).toEqual({ status: 400, body: { error: "bad-keys" } });
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
    const ok = await api(user, "POST", "/jobs/grant", { grantId, deviceId: "pixel7-1", keys: { tasks: dek } });
    expect(ok.body).toEqual([{ id: job.id, status: "done", resultCode: "ok" }]);
  });

  it("concurrent duplicate grants run the job once", async () => {
    const user = uid();
    const dek = newDek();
    await seed(user, dek);
    const calls = await mockOutbound(user);
    await dueJob(user);
    await fireAlarm(user);
    const grantId = crypto.randomUUID();
    const [a, b] = await Promise.all([
      api(user, "POST", "/jobs/grant", { grantId, deviceId: "pixel7-1", keys: { tasks: dek } }),
      api(user, "POST", "/jobs/grant", { grantId: crypto.randomUUID(), deviceId: "ext-1", keys: { tasks: dek } }),
    ]);
    expect([...a.body, ...b.body]).toHaveLength(1);
    expect(calls.filter((c) => c.url === "https://api.anthropic.com/v1/messages")).toHaveLength(1);
  });
});
