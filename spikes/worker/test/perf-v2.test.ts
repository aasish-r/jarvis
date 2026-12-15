// T12 numbers for FINDINGS-T12.md: grant body size for 500 refs, RK unwrap cost on the device side,
// and the server-side crypto a 500-record grant costs (RK imports, field decrypts, one seal), all inside
// workerd. Free plan caps CPU at 10 ms per request; these are wall-time upper bounds.
import { describe, expect, it } from "vitest";
import { b64uDecode, b64uEncode, decryptField, encryptField, importAesKey, rkKeyId } from "../src/crypto";
import { rkSealAad, sealToUser } from "../src/seal";
import { Device } from "./device";
import { keyStoreSize, mockOutbound, uid, api } from "./helpers";

const med = (xs: number[]) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)]!;
const ms = (x: number) => Math.round(x * 100) / 100;

describe("perf: v2 scoped grants", () => {
  it("500-record nightly-summary grant: body size, unwrap time, server crypto", async () => {
    const user = uid();
    const dev = await Device.create(user);
    await dev.registerSealingKey();
    await mockOutbound(user, { llmText: "ok" });
    const now = Date.now();
    for (let i = 0; i < 500; i += 50)
      await Promise.all(
        Array.from({ length: 50 }, (_, j) =>
          dev.putTask({
            id: `t_${crypto.randomUUID()}`, // realistic 38-char row ids
            title: `Task number ${i + j}: pay the electricity bill and call the plumber`,
            notes: "Some notes ".repeat(10),
            amountPaise: 100_000 + i + j,
            dueAt: now - 60_000,
          }),
        ),
      );
    const job = (await api(user, "POST", "/jobs", { kind: "nightly-summary", categories: ["tasks"], dueAt: now - 1000, notAfter: now + 3_600_000 })).body;
    await api(user, "GET", "/jobs/ready");

    // Device side: unwrap 500 RKs (AES-GCM under DEK[tasks]) from the real manifest, 5 rounds.
    const m = await dev.manifest(job.id);
    expect(m.records).toHaveLength(500);
    const unwrapPer100: number[] = [];
    for (let r = 0; r < 5; r++) {
      const t0 = performance.now();
      for (const rec of m.records) b64uEncode(await dev.unwrapRk(rec.ref, rec.rk));
      unwrapPer100.push(((performance.now() - t0) / 500) * 100);
    }
    const manifestBytes = new TextEncoder().encode(JSON.stringify(m)).byteLength;

    // The real grant, end to end (LLM mocked).
    const t0 = performance.now();
    const g = await dev.grant(job);
    const grantWall = performance.now() - t0;
    expect(g.body).toMatchObject({ status: "done", resultCode: "ok" });
    expect(await keyStoreSize(user)).toEqual({ grants: 0, keys: 0 });
    const grantBytes = new TextEncoder().encode(JSON.stringify(g.grantBody)).byteLength;
    // The PII mask + (mocked) Claude + rehydrate step's own wall time, from the content-free per-call record.
    const piiMs = ((await api(user, "GET", "/llm-calls")).body as { latencyMs: number }[])[0]!.latencyMs;

    // Server side, isolated: what the grant costs in crypto for 500 rows x 3 fields, plus one output seal.
    const rows = await Promise.all(
      Array.from({ length: 500 }, async (_, i) => {
        const raw = crypto.getRandomValues(new Uint8Array(32));
        const b64 = b64uEncode(raw);
        const k = await importAesKey(raw);
        const id = `t_${i}`;
        const kid = rkKeyId("tasks", id);
        return { id, b64, f: [await encryptField(k, kid, "tasks", id, "title", "Task title of normal length here"), await encryptField(k, kid, "tasks", id, "notes", "Some notes ".repeat(10)), await encryptField(k, kid, "tasks", id, "amountPaise", "129900")] };
      }),
    );
    const imp: number[] = [];
    const decr: number[] = [];
    for (let r = 0; r < 7; r++) {
      const a = performance.now();
      const keys = await Promise.all(rows.map((x) => importAesKey(b64uDecode(x.b64))));
      const b = performance.now();
      await Promise.all(
        rows.map(async (x, i) => {
          const kid = rkKeyId("tasks", x.id);
          for (const [c, col] of ["title", "notes", "amountPaise"].entries()) await decryptField(keys[i]!, kid, "tasks", x.id, col, x.f[c]!);
        }),
      );
      imp.push(b - a);
      decr.push(performance.now() - b);
    }
    // 1 ms clock resolution: time 50 seals per round and divide.
    const seals: number[] = [];
    for (let r = 0; r < 6; r++) {
      const a = performance.now();
      for (let i = 0; i < 50; i++)
        await sealToUser({ keyId: "seal:amk:1", publicKey: dev.sealPublic }, crypto.getRandomValues(new Uint8Array(32)), rkSealAad(user, "rk:summaries:s_x"));
      seals.push((performance.now() - a) / 50);
    }

    const syntheticIds = (n: number) => JSON.stringify({
      grantId: crypto.randomUUID(), deviceId: "pixel7-1", jobId: `j_${crypto.randomUUID()}`, expiresAt: Date.now(),
      recordKeys: Object.fromEntries(Array.from({ length: n }, () => [`tasks/t_${crypto.randomUUID()}`, b64uEncode(new Uint8Array(32))])),
    }).length;
    console.log(
      "PERF-V2",
      JSON.stringify({
        grantBodyBytes500: grantBytes,
        grantBodyBytes500Synthetic: syntheticIds(500),
        manifestBytes500: manifestBytes,
        deviceUnwrapPer100Ms: unwrapPer100.map(ms),
        serverImport500RkMs: { median: ms(med(imp.slice(1))), first: ms(imp[0]!), max: ms(Math.max(...imp.slice(1))) },
        serverDecrypt1500FieldsMs: { median: ms(med(decr.slice(1))), first: ms(decr[0]!), max: ms(Math.max(...decr.slice(1))) },
        sealOneRkMs: { median: ms(med(seals.slice(1))), first: ms(seals[0]!), max: ms(Math.max(...seals.slice(1))) },
        grantWallMs: ms(grantWall),
        piiStepWallMs: piiMs,
      }),
    );
  }, 60_000);
});
