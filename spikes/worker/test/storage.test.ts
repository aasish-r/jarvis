// AC1: content is stored only as field ciphertext; tampering fails closed.
import { runInDurableObject, SELF } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import canaries from "../../contracts/canaries.json";
import { api, newDek, stub, uid } from "./helpers";

const ALLOWED_PLAINTEXT: Record<string, string[]> = {
  tasks: ["id", "status", "dueAt", "createdAt", "updatedAt", "seq"],
  summaries: ["id", "jobId", "createdAt"],
  devices: ["id", "platform", "role", "fcmToken", "createdAt", "updatedAt"],
  jobs: ["id", "kind", "categories", "dueAt", "notAfter", "coalesceKey", "status", "attempts", "leaseUntil",
    "resultCode", "createdAt", "doneAt", "readyAt", "wakeSentAt", "grantedAt"],
  grants: ["id", "deviceId", "status", "results", "createdAt", "doneAt"],
  wake_stats: ["id", "deviceId", "jobId", "wakeSentAt", "pushReceivedAt", "grantSentAt", "deviceIdleState",
    "networkType", "createdAt"],
  llm_calls: ["id", "jobId", "detectorHitsAfterMask", "unresolvedPlaceholders", "requestBytes", "latencyMs", "createdAt"], // T8: counts only
  __drizzle_migrations: ["id", "hash", "created_at"],
};

function allCanaryStrings(): string[] {
  const out: string[] = [];
  for (const list of Object.values(canaries.never_send)) out.push(...list);
  out.push(...canaries.pseudonymise.third_party_names, ...canaries.pseudonymise.individual_payee);
  const t = canaries.sample_task;
  out.push(t.title, t.notes, String(t.amountPaise));
  // Distinctive words from the title/notes too, so a partial leak is caught.
  out.push("Goa trip", "charged twice", "refund form");
  return out;
}

describe("AC1: encrypted task storage", () => {
  it("stores the canary task as ciphertext only; the raw dump holds no canary", async () => {
    const user = uid();
    const dek = newDek();
    const t = canaries.sample_task;
    const put = await api(user, "POST", "/tasks", {
      ...t, status: "open", dueAt: Date.now(), grant: { keys: { tasks: dek } },
    });
    expect(put.status).toBe(200);

    const dump = await api<Record<string, Record<string, unknown>[]>>(user, "GET", "/debug/dump");
    expect(dump.status).toBe(200);
    const raw = JSON.stringify(dump.body);
    for (const c of allCanaryStrings()) expect(raw, `canary leaked: ${c.slice(0, 4)}…`).not.toContain(c);
    expect(raw).not.toContain(dek);

    // Every column outside the allowlist is an f1. field ciphertext under dek:tasks:1.
    expect(dump.body.tasks).toHaveLength(1);
    for (const [table, rows] of Object.entries(dump.body)) {
      const allowed = ALLOWED_PLAINTEXT[table];
      expect(allowed, `unexpected table ${table}`).toBeDefined();
      for (const row of rows)
        for (const [col, v] of Object.entries(row)) {
          if (allowed!.includes(col) || v === null) continue;
          expect(v, `${table}.${col}`).toMatch(/^f1\.dek:tasks:1\.[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]+$/);
        }
    }
    const row = dump.body.tasks![0]!;
    expect(row.id).toBe(t.id);
    expect(typeof row.amountPaise).toBe("string");

    // Round trip with the key.
    const list = await api(user, "POST", "/tasks/list", { grant: { keys: { tasks: dek } } });
    expect(list.status).toBe(200);
    expect(list.body).toEqual([
      { id: t.id, title: t.title, notes: t.notes, amountPaise: t.amountPaise, status: "open", dueAt: expect.any(Number) },
    ]);
  });

  it("uses a fresh IV for every write", async () => {
    const user = uid();
    const dek = newDek();
    for (let i = 0; i < 2; i++)
      await api(user, "POST", "/tasks", { id: "t_1", title: "same", status: "open", dueAt: 0, grant: { keys: { tasks: dek } } });
    const a = await api(user, "GET", "/debug/dump");
    await api(user, "POST", "/tasks", { id: "t_1", title: "same", status: "open", dueAt: 0, grant: { keys: { tasks: dek } } });
    const b = await api(user, "GET", "/debug/dump");
    expect(a.body.tasks[0].title).not.toBe(b.body.tasks[0].title);
    expect(b.body.tasks[0].seq).toBeGreaterThan(a.body.tasks[0].seq);
  });

  it("rejects writes without the tasks key and with a wrong key", async () => {
    const user = uid();
    const r1 = await api(user, "POST", "/tasks", { id: "t_1", title: "x", grant: { keys: { finance: newDek() } } });
    expect(r1).toEqual({ status: 403, body: { error: "missing-key-tasks" } });
    await api(user, "POST", "/tasks", { id: "t_1", title: "x", grant: { keys: { tasks: newDek() } } });
    const r2 = await api(user, "POST", "/tasks/list", { grant: { keys: { tasks: newDek() } } });
    expect(r2).toEqual({ status: 400, body: { error: "decrypt-failed" } });
  });
});

describe("tampering", () => {
  it("a ciphertext moved to another row fails to decrypt", async () => {
    const user = uid();
    const dek = newDek();
    for (const id of ["t_a", "t_b"])
      await api(user, "POST", "/tasks", { id, title: `title ${id}`, status: "open", dueAt: 0, grant: { keys: { tasks: dek } } });
    await runInDurableObject(stub(user), (_i, state) => {
      const a = state.storage.sql.exec<{ title: string }>("SELECT title FROM tasks WHERE id='t_a'").one();
      state.storage.sql.exec("UPDATE tasks SET title=? WHERE id='t_b'", a.title);
    });
    const r = await api(user, "POST", "/tasks/list", { grant: { keys: { tasks: dek } } });
    expect(r).toEqual({ status: 400, body: { error: "decrypt-failed" } });
  });

  it("a ciphertext moved to another column fails to decrypt", async () => {
    const user = uid();
    const dek = newDek();
    await api(user, "POST", "/tasks", { id: "t_a", title: "t", notes: "n", status: "open", dueAt: 0, grant: { keys: { tasks: dek } } });
    await runInDurableObject(stub(user), (_i, state) => {
      state.storage.sql.exec("UPDATE tasks SET notes=title WHERE id='t_a'");
    });
    const r = await api(user, "POST", "/tasks/list", { grant: { keys: { tasks: dek } } });
    expect(r).toEqual({ status: 400, body: { error: "decrypt-failed" } });
  });
});

describe("spike auth and transport", () => {
  it("rejects requests without the spike token", async () => {
    const res = await SELF.fetch("https://spike.test/v1/spike/u/u_x/debug/dump");
    expect(res.status).toBe(401);
    const res2 = await SELF.fetch("https://spike.test/v1/spike/u/u_x/debug/dump", { headers: { authorization: "Bearer nope" } });
    expect(res2.status).toBe(401);
  });

  it("refuses query strings, so keys cannot ride in the URL", async () => {
    const res = await SELF.fetch("https://spike.test/v1/spike/u/u_x/jobs/ready?tasks=abc", {
      headers: { authorization: "Bearer test-spike-token" },
    });
    expect(res.status).toBe(400);
  });

  it("keeps users apart: one object per user", async () => {
    const a = uid();
    const b = uid();
    await api(a, "POST", "/tasks", { id: "t_1", title: "x", grant: { keys: { tasks: newDek() } } });
    const dumpB = await api(b, "GET", "/debug/dump");
    expect(dumpB.body.tasks).toEqual([]);
  });
});
