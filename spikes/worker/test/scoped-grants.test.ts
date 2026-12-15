// T12: v2 scoped grants (crypto.md §5, api.md "Scoped grants (v2)"). A device never sends a real key
// (AMK or DEK): it writes ciphertext under per-record keys and grants a job only the record keys its
// manifest names, with a short expiry. v1 keeps working beside it (the other test files, unchanged).
import { runInDurableObject } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import canaries from "../../contracts/canaries.json";
import sealVectors from "../../contracts/vectors/seal.json";
import { b64uDecode } from "../src/crypto";
import { openSealed } from "../src/seal";
import type { UserVault } from "../src/vault";
import { checkManifest, Device, type Manifest, PolicyRefusal } from "./device";
import { api, keyStoreSize, mockOutbound, stub, uid } from "./helpers";

const MIN = 60_000;
const HOUR = 60 * MIN;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function waitFor(fn: () => Promise<boolean>, ms = 3000) {
  const end = Date.now() + ms;
  while (!(await fn())) {
    if (Date.now() > end) throw new Error("timeout");
    await sleep(20);
  }
}

// Three canary tasks. A is granted; B is in the manifest but the device leaves it out; C is outside the
// job's window, so it is never in the manifest.
const A = { ...canaries.sample_task }; // Rohan Iyer, meera.k92@okhdfcbank, 4110739000499717, BQKPR4821K, 9845012347
const B = {
  id: "t_canary_2",
  title: "Send Priyanka Deshpande the Diwali hamper list",
  notes: "Aadhaar 262169001444, card 5860445693813110, OTP 482193",
  amountPaise: 450000,
};
const C = {
  id: "t_canary_3",
  title: "Renew insurance for KA05MX4821 with SURESH NAIK",
  notes: "Account 50100482193377 IFSC HDFC0004821, email meera.krishnan92@example.com",
  amountPaise: 1250000,
};
const A_CANARIES = ["Rohan Iyer", "meera.k92@okhdfcbank", "4110739000499717", "BQKPR4821K", "9845012347", "Goa trip"];
const B_CANARIES = ["Priyanka Deshpande", "Diwali", "262169001444", "5860445693813110", "482193", "4500"];
const C_CANARIES = ["SURESH NAIK", "KA05MX4821", "50100482193377", "HDFC0004821", "meera.krishnan92@example.com", "insurance"];
const ALL_CANARIES = [
  ...Object.values(canaries.never_send).flat(),
  ...canaries.pseudonymise.third_party_names,
  ...canaries.pseudonymise.individual_payee,
  ...A_CANARIES,
  ...B_CANARIES,
  ...C_CANARIES,
];

type Job = { id: string; kind: string; notAfter: number | null; status: string };

/** A ready job (dueAt in the past; GET /jobs/ready sweeps it to ready). */
async function readyJob(user: string, kind = "nightly-summary", notAfter = Date.now() + HOUR): Promise<Job> {
  const now = Date.now();
  const j = (await api(user, "POST", "/jobs", { kind, categories: ["tasks"], dueAt: now - 1000, notAfter })).body as Job;
  await api(user, "GET", "/jobs/ready");
  return j;
}

const jobRow = async (user: string, id: string) => ((await api(user, "GET", "/jobs")).body as any[]).find((j) => j.id === id);

/** Moves a task's dueAt and updatedAt three days back: outside the 48 h window. */
async function age(user: string, id: string) {
  await runInDurableObject(stub(user), (_i, s) => {
    s.storage.sql.exec("UPDATE tasks_v2 SET dueAt = ?, updatedAt = ? WHERE id = ?", Date.now() - 72 * HOUR, Date.now() - 72 * HOUR, id);
  });
}

async function setup(opts: { llmEcho?: boolean; llmText?: string } = { llmEcho: true }) {
  const user = uid();
  const dev = await Device.create(user);
  expect((await dev.registerSealingKey()).status).toBe(200);
  const calls = await mockOutbound(user, opts);
  const now = Date.now();
  for (const t of [A, B, C]) expect((await dev.putTask({ ...t, dueAt: now - MIN })).status).toBe(200);
  await age(user, C.id);
  return { user, dev, calls };
}

const llmBodies = (calls: { url: string; body: string }[]) =>
  calls.filter((c) => c.url === "https://api.anthropic.com/v1/messages").map((c) => c.body);

describe("v2: no real key leaves the device", () => {
  it("no request body in the whole v2 flow contains the DEK, the AMK or the sealing private key", async () => {
    const { user, dev, calls } = await setup();
    // Interactive read: ciphertext down, decrypt on the device.
    const tasks = await dev.readTasks();
    expect(tasks.find((t) => t.id === A.id)).toEqual({ id: A.id, title: A.title, notes: A.notes, amountPaise: A.amountPaise });
    const job = await readyJob(user);
    const g = await dev.grant(job);
    expect(g.status).toBe(200);
    expect(g.body).toEqual({ id: job.id, status: "done", resultCode: "ok" });
    const [sum] = await dev.readSummaries();
    expect(sum!.body).toContain("Goa trip");

    expect(dev.sent.map((s) => s.path)).toEqual(["/v2/sealing-key", "/v2/tasks", "/v2/tasks", "/v2/tasks", "/v2/jobs/grant"]);
    const everything = [...dev.sent.map((s) => s.body), ...llmBodies(calls)].join("\n");
    for (const secret of dev.secretStrings()) expect(everything.includes(secret), "a real key was sent").toBe(false);
    // The grant carries exactly the manifest's record keys, each a 32-byte RK.
    expect(Object.keys(g.grantBody.recordKeys).sort()).toEqual([`tasks/${A.id}`, `tasks/${B.id}`]);
    for (const v of Object.values(g.grantBody.recordKeys)) expect(b64uDecode(v)).toHaveLength(32);
  });

  it("the server refuses a v2 body that carries keys", async () => {
    const user = uid();
    const r = await api(user, "POST", "/v2/tasks", { id: "t_1", title: "x", rk: "x", grant: { keys: { tasks: "abc" } } });
    expect(r).toEqual({ status: 400, body: { error: "no-keys-in-v2" } });
    const r2 = await api(user, "POST", "/v2/tasks", { id: "t_1", title: "plaintext title", rk: "w1.x" });
    expect(r2).toEqual({ status: 400, body: { error: "bad-title" } });
  });
});

describe("v2: a grant opens only its rows", () => {
  it("the manifest follows the 48 h window; the summary holds only granted canaries", async () => {
    const { user, dev, calls } = await setup();
    const job = await readyJob(user);
    const m = await dev.manifest(job.id);
    expect(m.records.map((r) => r.ref).sort()).toEqual([`tasks/${A.id}`, `tasks/${B.id}`]); // C is outside the window
    for (const r of m.records) expect(r.rk).toMatch(/^w1\.dek:tasks:1\./);

    // Grant A only: B is in the manifest but stays unreadable, C was never offered.
    const g = await dev.grant(job, { only: (ref) => ref === `tasks/${A.id}` });
    expect(g.body).toEqual({ id: job.id, status: "done", resultCode: "ok" });

    const sent = llmBodies(calls).join("\n");
    for (const c of [...B_CANARIES, ...C_CANARIES]) expect(sent.includes(c), `ungranted ${c} reached Claude`).toBe(false);
    expect(sent).toContain("Goa trip");

    const [sum] = await dev.readSummaries();
    for (const c of A_CANARIES) expect(sum!.body, `granted ${c} missing`).toContain(c);
    for (const c of [...B_CANARIES, ...C_CANARIES]) expect(sum!.body.includes(c), `ungranted ${c} in summary`).toBe(false);
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
  });

  it("ref-not-in-manifest: a ref outside the manifest is rejected and nothing runs", async () => {
    const { user, dev } = await setup();
    const job = await readyJob(user);
    const m = await dev.manifest(job.id);
    const rows = (await dev.request<any[]>("GET", "/v2/tasks")).body;
    const rkC = rows.find((r) => r.id === C.id).rk as string;
    const rkA = m.records.find((r) => r.ref === `tasks/${A.id}`)!.rk;
    const { b64uEncode } = await import("../src/crypto");
    const grantId = crypto.randomUUID();
    const base = { grantId, deviceId: dev.deviceId, jobId: job.id, expiresAt: Date.now() + 5 * MIN };
    // A (in manifest) plus C (outside): the whole grant is refused.
    const bad = await dev.request("POST", "/v2/jobs/grant", {
      ...base,
      recordKeys: {
        [`tasks/${A.id}`]: b64uEncode(await dev.unwrapRk(`tasks/${A.id}`, rkA)),
        [`tasks/${C.id}`]: b64uEncode(await dev.unwrapRk(`tasks/${C.id}`, rkC)),
      },
    });
    expect(bad).toEqual({ status: 400, body: { error: "ref-not-in-manifest" } });
    const bad2 = await dev.request("POST", "/v2/jobs/grant", { ...base, recordKeys: { "journal/j_1": b64uEncode(new Uint8Array(32)) } });
    expect(bad2).toEqual({ status: 400, body: { error: "ref-not-in-manifest" } });
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
    expect((await jobRow(user, job.id)).status).toBe("ready");
    // The refused grantId was not recorded, so the device can retry with a valid grant.
    const ok = await dev.grant(job, { grantId });
    expect(ok.body).toEqual({ id: job.id, status: "done", resultCode: "ok" });
  });
});

describe("v2: device-side policy", () => {
  const now = Date.now();
  const rec = (i: number, extra: Partial<Manifest["records"][0]> = {}) => ({ ref: `tasks/t_${i}`, rk: "w1.x", dueAt: now, updatedAt: now, ...extra });
  const exp = { jobId: "j_1", kind: "nightly-summary" };

  it("accepts an in-policy manifest and refuses over-broad ones", () => {
    const ok: Manifest = { jobId: "j_1", kind: "nightly-summary", records: Array.from({ length: 500 }, (_, i) => rec(i)) };
    expect(checkManifest(ok, exp, now)).toBe(ok);
    const refuse = (m: Manifest, e = exp) => {
      try {
        checkManifest(m, e, now);
        return "accepted";
      } catch (err) {
        return (err as PolicyRefusal).reason;
      }
    };
    expect(refuse({ ...ok, records: Array.from({ length: 501 }, (_, i) => rec(i)) })).toBe("too-many-records");
    expect(refuse({ ...ok, records: [rec(1), { ...rec(2), ref: "journal/j_2" }] })).toBe("table-not-allowed");
    expect(refuse({ ...ok, records: [rec(1, { dueAt: now - 72 * HOUR, updatedAt: now - 49 * HOUR })] })).toBe("outside-window");
    expect(refuse({ ...ok, records: [rec(1), rec(1)] })).toBe("duplicate-ref");
    expect(refuse({ ...ok, records: [{ ...rec(1), ref: "tasks/../amk" }] })).toBe("bad-ref");
    expect(refuse({ ...ok, kind: "export-everything" }, { jobId: "j_1", kind: "export-everything" })).toBe("unknown-kind");
    expect(refuse(ok, { jobId: "j_2", kind: "nightly-summary" })).toBe("job-mismatch");
    expect(refuse({ jobId: "j_1", kind: "wake-probe", records: [rec(1)] }, { jobId: "j_1", kind: "wake-probe" })).toBe("table-not-allowed");
  });

  it("a server that widens its manifest (501 refs, or another table) gets nothing: no grant is sent", async () => {
    const user = uid();
    const dev = await Device.create(user);
    await dev.registerSealingKey();
    await mockOutbound(user);
    const now = Date.now();
    // 501 in-window tasks; the honest server query stops at 500.
    await runInDurableObject(stub(user), (_i, s) => {
      for (let i = 0; i < 501; i++)
        s.storage.sql.exec(
          "INSERT INTO tasks_v2 (id,title,rk,status,dueAt,createdAt,updatedAt,seq) VALUES (?,?,?,?,?,?,?,?)",
          `t_${i}`, "f1.rk:tasks:x:1.AAAAAAAAAAAAAAAA.AA", "w1.dek:tasks:1.AAAAAAAAAAAAAAAA.AA", "open", now, now, now, i + 1,
        );
    });
    const honest = await readyJob(user);
    expect((await dev.manifest(honest.id)).records).toHaveLength(500);

    // A compromised server rewrites the frozen manifest to ask for 501 records.
    const greedy = await readyJob(user);
    await dev.manifest(greedy.id);
    await runInDurableObject(stub(user), (_i, s) => {
      s.storage.sql.exec("UPDATE job_manifests SET refs = ? WHERE jobId = ?", JSON.stringify(Array.from({ length: 501 }, (_, i) => `tasks/t_${i}`)), greedy.id);
    });
    await expect(dev.grant(greedy)).rejects.toThrow(PolicyRefusal);

    // ... or for a record from a table the kind may not touch (the wake-probe record, sealed to the user).
    const probe = await readyJob(user, "wake-probe");
    await dev.manifest(probe.id);
    const sneaky = await readyJob(user);
    await dev.manifest(sneaky.id);
    await runInDurableObject(stub(user), (_i, s) => {
      s.storage.sql.exec("UPDATE job_manifests SET refs = ? WHERE jobId = ?", JSON.stringify(["tasks/t_1", "probes/p_wake"]), sneaky.id);
    });
    await expect(dev.grant(sneaky)).rejects.toThrow(PolicyRefusal);

    expect(dev.refusals).toEqual([
      { jobId: greedy.id, reason: "too-many-records" },
      { jobId: sneaky.id, reason: "table-not-allowed" },
    ]);
    expect(dev.sent.filter((s) => s.path === "/v2/jobs/grant")).toEqual([]);
    expect((await jobRow(user, greedy.id)).status).toBe("ready");
  });
});

describe("v2: expiry", () => {
  it("bad-expiry: past, now, more than 10 minutes ahead, past the job's notAfter, not a number", async () => {
    const { user, dev } = await setup();
    const job = await readyJob(user, "nightly-summary", Date.now() + 7 * MIN);
    await dev.manifest(job.id);
    const now = Date.now();
    for (const expiresAt of [now - 1000, now - 1, now + 10 * MIN + 5000, now + 8 * MIN, "soon", null]) {
      const r = await dev.grant(job, { expiresAt: expiresAt as number });
      expect(r, String(expiresAt)).toMatchObject({ status: 400, body: { error: "bad-expiry" } });
    }
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
    expect((await jobRow(user, job.id)).status).toBe("ready");
    const ok = await dev.grant(job, { expiresAt: Date.now() + 6 * MIN });
    expect(ok.body).toMatchObject({ status: "done", resultCode: "ok" });
  });

  it("keys are held only while the job runs, then dropped", async () => {
    const { user, dev } = await setup();
    let during: { grants: number; keys: number } | undefined;
    await runInDurableObject(stub(user), (inst: UserVault) => {
      const real = inst.summarizer;
      inst.summarizer = async (tasks, deps) => {
        during = inst.keyStoreSizeForTest();
        return real(tasks, deps);
      };
    });
    const job = await readyJob(user);
    const g = await dev.grant(job);
    expect(g.body).toMatchObject({ status: "done" });
    expect(during).toEqual({ grants: 1, keys: 2 });
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
  });

  it("keys are dropped at expiresAt even if no job ran (timer), and the alarm backs the timer up", async () => {
    const user = uid();
    const k = (await import("./helpers")).newDek;
    // Timer path.
    await runInDurableObject(stub(user), (inst: UserVault) =>
      inst.admitGrantForTest("g-timer", Date.now() + 300, { "tasks/t_1": k(), "tasks/t_2": k() }),
    );
    expect(await keyStoreSize(user)).toEqual({ grants: 1, keys: 2 });
    await waitFor(async () => (await keyStoreSize(user)).keys === 0);
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });

    // Alarm path: the timer is gone (as if lost); the object's alarm is at expiresAt and drops the keys.
    const expiresAt = Date.now() + 400;
    await runInDurableObject(stub(user), (inst: UserVault) => inst.admitGrantForTest("g-alarm", expiresAt, { "tasks/t_1": k() }, true));
    const alarm = await runInDurableObject(stub(user), (_i, s) => s.storage.getAlarm());
    expect(alarm).toBe(expiresAt);
    expect(await keyStoreSize(user)).toEqual({ grants: 1, keys: 1 });
    await waitFor(async () => (await keyStoreSize(user)).keys === 0);
  });

  it("a job still running at expiresAt fails with grant-expired, stores nothing, and its keys are gone mid-run", async () => {
    const { user, dev } = await setup();
    let release!: () => void;
    const hang = new Promise<void>((r) => (release = r));
    let entered = false;
    await runInDurableObject(stub(user), (inst: UserVault) => {
      inst.summarizer = async () => {
        entered = true;
        await hang;
        return "too late";
      };
    });
    const job = await readyJob(user);
    const pending = dev.grant(job, { expiresAt: Date.now() + 700 });
    await waitFor(async () => entered);
    expect(await keyStoreSize(user)).toEqual({ grants: 1, keys: 2 });
    // Past expiresAt, with the job still inside its LLM call: the keys are already gone.
    await waitFor(async () => (await keyStoreSize(user)).keys === 0);
    release();
    const g = await pending;
    expect(g.body).toEqual({ id: job.id, status: "failed", resultCode: "grant-expired" });
    expect((await dev.request<any[]>("GET", "/v2/summaries")).body).toEqual([]);
    // The job is over: re-sending the same keys under a new grant opens nothing.
    const again = await dev.request("POST", "/v2/jobs/grant", { ...g.grantBody, grantId: crypto.randomUUID(), expiresAt: Date.now() + MIN });
    expect(again).toEqual({ status: 409, body: { error: "job-not-ready" } });
  });
});

describe("v2: server-created records", () => {
  it("the summary is stored under a fresh RK sealed to the user; the raw dump has no canary and no unwrapped key", async () => {
    const { user, dev } = await setup();
    const job = await readyJob(user);
    const g = await dev.grant(job);
    expect(g.body).toMatchObject({ status: "done" });

    const dump = await api<Record<string, Record<string, unknown>[]>>(user, "GET", "/debug/dump");
    const raw = JSON.stringify(dump.body);
    for (const c of ALL_CANARIES) expect(raw.includes(c), `canary in dump: ${c.slice(0, 4)}…`).toBe(false);
    const [sum] = await dev.readSummaries(); // opened with the sealing private key, on the device
    expect(sum!.body).toContain("Rohan Iyer");
    const keys = [...dev.secretStrings(), ...Object.values(g.grantBody.recordKeys), sum!.rkB64u];
    for (const k of keys) expect(raw.includes(k), "unwrapped key in dump").toBe(false);

    // Every v2 content column is f1. under its own row's RK; RKs are wrapped (w1.) or sealed (s1.).
    for (const r of dump.body.tasks_v2!) {
      for (const col of ["title", "notes", "amountPaise"]) expect(r[col]).toMatch(new RegExp(`^f1\\.rk:tasks:${r.id}:1\\.`));
      expect(r.rk).toMatch(/^w1\.dek:tasks:1\.[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]{64}$/);
    }
    const s = dump.body.summaries_v2![0]!;
    expect(s.body).toMatch(new RegExp(`^f1\\.rk:summaries:${s.id}:1\\.`));
    expect(s.rk).toMatch(/^s1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{1494}\.[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]+$/); // 1120-byte capsule
    expect(dump.body.summaries ?? []).toEqual([]); // nothing under a DEK
    expect(JSON.parse(dump.body.job_manifests![0]!.refs as string).sort()).toEqual([`tasks/${A.id}`, `tasks/${B.id}`]); // ids only
  });

  it("wake-probe: one server-created probe record, sealed to the user; the device opens and grants it; no Claude call", async () => {
    const user = uid();
    const dev = await Device.create(user);
    const calls = await mockOutbound(user);
    const job = await readyJob(user, "wake-probe");
    expect((await dev.request("GET", `/jobs/${job.id}/manifest`)).body).toEqual({ error: "no-sealing-key" });
    await dev.registerSealingKey();
    const g = await dev.grant(job);
    expect(g.manifest.records).toEqual([{ ref: "probes/p_wake", rk: expect.stringMatching(/^s1\./) }]);
    expect(g.body).toEqual({ id: job.id, status: "done", resultCode: "ok" });
    // A second probe reuses the same record.
    const job2 = await readyJob(user, "wake-probe");
    expect((await dev.grant(job2)).body).toMatchObject({ status: "done", resultCode: "ok" });
    expect((await api(user, "GET", "/debug/dump")).body.probes_v2).toHaveLength(1);
    expect(calls).toHaveLength(0);
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
  });

  it("the s1. opener follows crypto.md §3: it opens every shared seal vector (workerd, Chromium, Android)", async () => {
    for (const v of sealVectors) {
      const e = v.envelope;
      const pt = await openSealed(`s1.${e.h}.${e.c}.${e.iv}.${e.ct}`, b64uDecode(v.recipientSeed), v.keyId, b64uDecode(v.extraAad));
      expect(new TextDecoder().decode(pt)).toBe(v.plaintext);
      await expect(openSealed(`s1.${e.h}.${e.c}.${e.iv}.${e.ct}`, b64uDecode(v.recipientSeed), v.keyId, new Uint8Array(1))).rejects.toThrow();
    }
  });
});

describe("v2: idempotency", () => {
  it("replaying a grantId changes nothing, even with different keys", async () => {
    const { user, dev, calls } = await setup();
    const job = await readyJob(user);
    const g = await dev.grant(job);
    expect(g.body).toEqual({ id: job.id, status: "done", resultCode: "ok" });
    const before = JSON.stringify((await api(user, "GET", "/debug/dump")).body);
    const replay = await dev.request("POST", "/v2/jobs/grant", g.grantBody);
    expect(replay).toEqual({ status: 200, body: g.body });
    const replay2 = await dev.request("POST", "/v2/jobs/grant", { ...g.grantBody, recordKeys: { "tasks/zzz": "AAAA" }, expiresAt: 1 });
    expect(replay2).toEqual({ status: 200, body: g.body });
    expect(JSON.stringify((await api(user, "GET", "/debug/dump")).body)).toBe(before);
    expect(llmBodies(calls)).toHaveLength(1);
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
  });
});
