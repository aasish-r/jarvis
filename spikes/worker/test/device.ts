// T12: a test "device" for v2 scoped grants (crypto.md §5). It holds the AMK, DEK[tasks] and the
// sealing private key, and never sends any of them: it encrypts each task under its own record key
// (RK), wraps the RK under the DEK, checks a job's manifest against the per-kind policy compiled into
// the client, unwraps the RKs locally and grants only those. Every request body it sends is kept in
// `sent`, so tests can scan them for key bytes.
import { SELF } from "cloudflare:test";
import { b64uDecode, b64uEncode, CryptoError, decryptField, encryptField, importAesKey, rkKeyId, rkWrappedKeyId } from "../src/crypto";
import { openSealed, rkSealAad } from "../src/seal";
import { TOKEN } from "./helpers";

const enc = new TextEncoder();
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const subtle = (): any => crypto.subtle;
export const SEAL_KEY_ID = "seal:amk:1";
const DEK_ID = "dek:tasks:1";

// ---- per-kind policy (compiled into clients; the server cannot widen it) ---------------------------
export interface JobPolicy {
  tables: string[];
  /** Each record's dueAt or updatedAt must fall in [now - windowMs, now + skew]; null = no window. */
  windowMs: number | null;
  maxRecords: number;
}
export const POLICIES: Record<string, JobPolicy> = {
  "nightly-summary": { tables: ["tasks"], windowMs: 48 * 3_600_000, maxRecords: 500 },
  "wake-probe": { tables: ["probes"], windowMs: null, maxRecords: 1 },
};
const CLOCK_SKEW_MS = 5 * 60_000;
const ROW_ID = /^[A-Za-z0-9_-]{1,100}$/;

export interface ManifestRecord {
  ref: string;
  rk: string;
  dueAt?: number;
  updatedAt?: number;
}
export interface Manifest {
  jobId: string;
  kind: string;
  records: ManifestRecord[];
}

export class PolicyRefusal extends Error {
  constructor(public reason: string) {
    super(`policy-refused:${reason}`);
    this.name = "PolicyRefusal";
  }
}

/** The device-side policy check. Throws PolicyRefusal; returns the manifest unchanged when it is in policy. */
export function checkManifest(m: Manifest, expected: { jobId: string; kind: string }, now = Date.now()): Manifest {
  const p = POLICIES[m.kind];
  if (!p) throw new PolicyRefusal("unknown-kind");
  if (m.jobId !== expected.jobId || m.kind !== expected.kind) throw new PolicyRefusal("job-mismatch");
  if (!Array.isArray(m.records)) throw new PolicyRefusal("bad-manifest");
  if (m.records.length > p.maxRecords) throw new PolicyRefusal("too-many-records");
  const seen = new Set<string>();
  for (const r of m.records) {
    const i = r.ref.indexOf("/");
    const table = r.ref.slice(0, i);
    const rowId = r.ref.slice(i + 1);
    if (i < 1 || !ROW_ID.test(rowId)) throw new PolicyRefusal("bad-ref");
    if (seen.has(r.ref)) throw new PolicyRefusal("duplicate-ref");
    seen.add(r.ref);
    if (!p.tables.includes(table)) throw new PolicyRefusal("table-not-allowed");
    if (p.windowMs != null) {
      const inWindow = (t: unknown) => typeof t === "number" && t >= now - p.windowMs! && t <= now + CLOCK_SKEW_MS;
      if (!inWindow(r.dueAt) && !inWindow(r.updatedAt)) throw new PolicyRefusal("outside-window");
    }
  }
  return m;
}

// ---- crypto.md §1 wrapping (device side only) -------------------------------------------------------
const wrapAad = (userId: string, wrappedKeyId: string, kekId: string) =>
  enc.encode(`jarvis-wrap-v1|${userId}|${wrappedKeyId}|${kekId}`);

async function wrapKey(kek: CryptoKey, kekId: string, userId: string, wrappedKeyId: string, key: Uint8Array) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: wrapAad(userId, wrappedKeyId, kekId) }, kek, key);
  return `w1.${kekId}.${b64uEncode(iv)}.${b64uEncode(new Uint8Array(ct))}`;
}

async function unwrapKey(kek: CryptoKey, kekId: string, userId: string, wrappedKeyId: string, stored: string) {
  const p = stored.split(".");
  if (p.length !== 4 || p[0] !== "w1" || p[1] !== kekId) throw new CryptoError("bad-wrapped");
  const pt = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: b64uDecode(p[2]!), additionalData: wrapAad(userId, wrappedKeyId, kekId) },
    kek,
    b64uDecode(p[3]!),
  );
  return new Uint8Array(pt);
}

export interface DeviceTask {
  id: string;
  title: string;
  notes?: string | null;
  amountPaise?: number | null;
  status?: string;
  dueAt?: number;
}

export class Device {
  /** Every serialized request body this device sent, in order. */
  readonly sent: { path: string; body: string }[] = [];
  /** Manifests this device refused, with the reason ("refused and logged"). */
  readonly refusals: { jobId: string; reason: string }[] = [];
  /** The device's real keys. Exposed only so tests can scan for them; never sent. */
  readonly amk = crypto.getRandomValues(new Uint8Array(32));
  readonly dek = crypto.getRandomValues(new Uint8Array(32));
  /** The DEK as the server would store it (wrapped by the AMK). Not used by v2 routes. */
  wrappedDek = "";
  private dekKey!: CryptoKey;
  private sealSeed!: Uint8Array;
  sealPublic!: string;

  private constructor(
    readonly userId: string,
    readonly deviceId: string,
  ) {}

  static async create(userId: string, deviceId = "pixel7-1"): Promise<Device> {
    const d = new Device(userId, deviceId);
    d.dekKey = await crypto.subtle.importKey("raw", d.dek, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
    const amkKey = await crypto.subtle.importKey("raw", d.amk, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
    d.wrappedDek = await wrapKey(amkKey, "amk:amk:1", userId, DEK_ID, d.dek);
    const kp = await subtle().generateKey({ name: "MLKEM768-X25519" }, true, ["encapsulateBits", "decapsulateBits"]);
    d.sealSeed = new Uint8Array(await subtle().exportKey("raw-seed", kp.privateKey));
    d.sealPublic = b64uEncode(new Uint8Array(await subtle().exportKey("raw-public", kp.publicKey)));
    return d;
  }

  /** Every encoding of a real key a careless client might send: b64u, base64, hex. */
  secretStrings(): string[] {
    const forms = (b: Uint8Array) => [
      b64uEncode(b),
      btoa(String.fromCharCode(...b)),
      [...b].map((x) => x.toString(16).padStart(2, "0")).join(""),
    ];
    return [...forms(this.dek), ...forms(this.amk), ...forms(this.sealSeed)];
  }

  async request<T = any>(method: "GET" | "POST", path: string, body?: unknown) {
    const s = body === undefined ? undefined : JSON.stringify(body);
    if (s !== undefined) this.sent.push({ path, body: s });
    const res = await SELF.fetch(`https://spike.test/v1/spike/u/${this.userId}${path}`, {
      method,
      headers: { authorization: `Bearer ${TOKEN}`, "content-type": "application/json" },
      body: s,
    });
    return { status: res.status, body: (await res.json()) as T };
  }

  registerSealingKey() {
    return this.request("POST", "/v2/sealing-key", { keyId: SEAL_KEY_ID, publicKey: this.sealPublic });
  }

  /** Encrypts a task under a fresh RK, wraps the RK under DEK[tasks] and stores it. No key leaves the device. */
  async putTask(t: DeviceTask) {
    const raw = crypto.getRandomValues(new Uint8Array(32));
    const rk = await wrapKey(this.dekKey, DEK_ID, this.userId, rkWrappedKeyId("tasks", t.id), raw);
    const key = await importAesKey(raw); // zeroes raw
    const kid = rkKeyId("tasks", t.id);
    const body = {
      id: t.id,
      status: t.status ?? "open",
      dueAt: t.dueAt ?? 0,
      title: await encryptField(key, kid, "tasks", t.id, "title", t.title),
      notes: t.notes == null ? null : await encryptField(key, kid, "tasks", t.id, "notes", t.notes),
      amountPaise: t.amountPaise == null ? null : await encryptField(key, kid, "tasks", t.id, "amountPaise", String(t.amountPaise)),
      rk,
    };
    return this.request("POST", "/v2/tasks", body);
  }

  /** Unwraps one record's RK locally: w1. under DEK[tasks], or s1. with the sealing private key. */
  async unwrapRk(ref: string, rk: string): Promise<Uint8Array> {
    const i = ref.indexOf("/");
    const wrappedKeyId = rkWrappedKeyId(ref.slice(0, i), ref.slice(i + 1));
    if (rk.startsWith("w1.")) return unwrapKey(this.dekKey, DEK_ID, this.userId, wrappedKeyId, rk);
    if (rk.startsWith("s1.")) return openSealed(rk, this.sealSeed, SEAL_KEY_ID, rkSealAad(this.userId, wrappedKeyId));
    throw new CryptoError("bad-rk");
  }

  /** Interactive read: fetch ciphertext, decrypt locally. Sends no keys. */
  async readTasks() {
    const rows = (await this.request<any[]>("GET", "/v2/tasks")).body;
    return Promise.all(
      rows.map(async (r) => {
        const key = await importAesKey(await this.unwrapRk(`tasks/${r.id}`, r.rk));
        const kid = rkKeyId("tasks", r.id);
        return {
          id: r.id as string,
          title: await decryptField(key, kid, "tasks", r.id, "title", r.title),
          notes: r.notes == null ? null : await decryptField(key, kid, "tasks", r.id, "notes", r.notes),
          amountPaise: r.amountPaise == null ? null : Number(await decryptField(key, kid, "tasks", r.id, "amountPaise", r.amountPaise)),
        };
      }),
    );
  }

  /** Opens server-created summaries with the sealing private key. */
  async readSummaries() {
    const rows = (await this.request<any[]>("GET", "/v2/summaries")).body;
    return Promise.all(
      rows.map(async (r) => {
        const raw = await this.unwrapRk(`summaries/${r.id}`, r.rk);
        const rkB64u = b64uEncode(raw);
        const key = await importAesKey(raw);
        return {
          id: r.id as string,
          jobId: r.jobId as string,
          rkB64u,
          body: await decryptField(key, rkKeyId("summaries", r.id), "summaries", r.id, "body", r.body),
        };
      }),
    );
  }

  async manifest(jobId: string): Promise<Manifest> {
    const r = await this.request<Manifest>("GET", `/jobs/${jobId}/manifest`);
    if (r.status !== 200) throw new Error(`manifest-${r.status}`);
    return r.body;
  }

  /**
   * The job flow: fetch the manifest, refuse it unless it is in policy, unwrap only the RKs it names
   * (optionally fewer), and grant them with a short expiry.
   */
  async grant(
    job: { id: string; kind: string; notAfter?: number | null },
    opts: { grantId?: string; expiresAt?: number; only?: (ref: string) => boolean } = {},
  ) {
    const m = await this.manifest(job.id);
    try {
      checkManifest(m, { jobId: job.id, kind: job.kind });
    } catch (e) {
      if (e instanceof PolicyRefusal) this.refusals.push({ jobId: job.id, reason: e.reason });
      throw e;
    }
    const recordKeys: Record<string, string> = {};
    for (const r of m.records) {
      if (opts.only && !opts.only(r.ref)) continue;
      const raw = await this.unwrapRk(r.ref, r.rk);
      recordKeys[r.ref] = b64uEncode(raw);
      raw.fill(0);
    }
    const now = Date.now();
    const expiresAt = "expiresAt" in opts ? opts.expiresAt : Math.min(now + 5 * 60_000, job.notAfter ?? Infinity);
    const body = { grantId: opts.grantId ?? crypto.randomUUID(), deviceId: this.deviceId, jobId: job.id, expiresAt, recordKeys };
    const res = await this.request("POST", "/v2/jobs/grant", body);
    return { ...res, manifest: m, grantBody: body };
  }
}
