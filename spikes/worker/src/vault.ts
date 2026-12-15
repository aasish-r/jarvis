// UserVault: one SQLite-backed Durable Object per user (idFromName(userId)).
// Stores content only as field ciphertext (crypto.md §2), runs a content-free job backlog that waits
// for a device grant, and holds granted keys in memory only for the duration of one grant.
import { DurableObject } from "cloudflare:workers";
import { and, asc, eq, inArray, isNotNull, lte, sql } from "drizzle-orm";
import { drizzle, type DrizzleSqliteDODatabase } from "drizzle-orm/durable-sqlite";
import { migrate } from "drizzle-orm/durable-sqlite/migrator";
import {
  CATEGORIES,
  type Category,
  CryptoError,
  decryptField,
  dekKeyId,
  encryptField,
  importDek,
} from "./crypto";
import { FcmSender, parseServiceAccount } from "./fcm";
import migrations from "./migrations";
import { devices, grants, jobs, llmCalls, schema, summaries, tasks, wakeStats } from "./schema";
import { makePiiSummarizer, PiiBlockedError } from "./pii-summarize";
import { percentiles } from "./stats";
import { type PlainTask, type Summarizer, SUMMARY_MODEL, LlmError } from "./summarize";

export interface Env {
  USER_VAULT: DurableObjectNamespace<UserVault>;
  SPIKE_TOKEN: string;
  FCM_SERVICE_ACCOUNT?: string;
  ANTHROPIC_API_KEY?: string;
  PROBE_USER_ID?: string;
}

type KeyMap = Map<Category, CryptoKey>;
type JobStatus = "scheduled" | "ready" | "running" | "done" | "failed" | "expired";
const PENDING: JobStatus[] = ["scheduled", "ready", "running"];
const LEASE_MS = 5 * 60_000;
const MISSED_WAKE_MS = 30 * 60_000;
const DAY_MS = 86_400_000;

class HttpError extends Error {
  constructor(
    public status: number,
    public code: string,
  ) {
    super(code);
  }
}

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json" } });

function str(v: unknown, name: string, max = 200): string {
  if (typeof v !== "string" || v.length === 0 || v.length > max) throw new HttpError(400, `bad-${name}`);
  return v;
}
function optStr(v: unknown, name: string, max = 20_000): string | null {
  if (v == null) return null;
  if (typeof v !== "string" || v.length > max) throw new HttpError(400, `bad-${name}`);
  return v;
}
function int(v: unknown, name: string, dflt?: number): number {
  if (v == null && dflt !== undefined) return dflt;
  if (typeof v !== "number" || !Number.isSafeInteger(v) || v < 0) throw new HttpError(400, `bad-${name}`);
  return v;
}
function isCategory(c: unknown): c is Category {
  return typeof c === "string" && (CATEGORIES as readonly string[]).includes(c);
}

export class UserVault extends DurableObject<Env> {
  private db: DrizzleSqliteDODatabase<typeof schema>;
  /** In-memory key store: grant/request id → imported keys. Must be empty whenever no grant runs. */
  private keyStore = new Map<string, KeyMap>();
  private fcm: FcmSender | null | undefined;
  /** The PII layer (spikes/pii) sits in front of the LLM call. Replaceable in tests. */
  summarizer: Summarizer = makePiiSummarizer();
  /** Indirection so tests (and T8) can capture outgoing requests. */
  fetchImpl: typeof fetch = (...a) => fetch(...a);

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    this.db = drizzle(ctx.storage, { schema });
    ctx.blockConcurrencyWhile(async () => {
      await migrate(this.db, migrations);
    });
  }

  // ---- test-only hook ---------------------------------------------------------------------------
  /** Number of key maps (and keys) held in memory right now. Used by tests to prove keys were dropped. */
  keyStoreSizeForTest(): { grants: number; keys: number } {
    let keys = 0;
    for (const m of this.keyStore.values()) keys += m.size;
    return { grants: this.keyStore.size, keys };
  }

  // ---- key handling ---------------------------------------------------------------------------
  /** Imports granted keys, runs fn, then drops every key regardless of outcome. */
  private async withKeys<T>(
    holderId: string,
    rawKeys: unknown,
    fn: (keys: KeyMap) => Promise<T>,
  ): Promise<T> {
    if (rawKeys == null || typeof rawKeys !== "object") throw new HttpError(400, "bad-keys");
    const raw = rawKeys as Record<string, unknown>;
    const keys: KeyMap = new Map();
    this.keyStore.set(holderId, keys);
    try {
      for (const name of Object.keys(raw)) {
        const v = raw[name];
        delete raw[name]; // drop the b64u string from the parsed body as soon as it is imported
        if (!isCategory(name) || typeof v !== "string") throw new HttpError(400, "bad-keys");
        try {
          keys.set(name, await importDek(v));
        } catch {
          throw new HttpError(400, "bad-keys");
        }
      }
      return await fn(keys);
    } finally {
      keys.clear();
      this.keyStore.delete(holderId);
    }
  }

  private key(keys: KeyMap, c: Category): CryptoKey {
    const k = keys.get(c);
    if (!k) throw new HttpError(403, `missing-key-${c}`);
    return k;
  }

  // ---- routing --------------------------------------------------------------------------------
  override async fetch(req: Request): Promise<Response> {
    const url = new URL(req.url);
    const route = `${req.method} ${url.pathname}`;
    try {
      const body = req.method === "POST" ? await this.readJson(req) : undefined;
      switch (route) {
        case "POST /devices":
          return json(this.upsertDevice(body));
        case "POST /tasks":
          return json(await this.putTask(body));
        case "POST /tasks/list":
          return json(await this.listTasks(body));
        case "POST /summaries/list":
          return json(await this.listSummaries(body));
        case "GET /debug/dump":
          return json(this.dump());
        case "POST /jobs":
          return json(await this.createJob(body));
        case "GET /jobs":
          return json(this.allJobs());
        case "GET /jobs/ready":
          return json(await this.readyJobs());
        case "POST /jobs/grant":
          return json(await this.grant(body));
        case "POST /wake-stats":
          return json(this.recordWake(body));
        case "GET /wake-stats":
          return json(this.wakeStatsReport());
        case "GET /llm-calls":
          return json(this.db.select().from(llmCalls).orderBy(asc(llmCalls.createdAt)).all());
        default:
          return json({ error: "not-found" }, 404);
      }
    } catch (e) {
      if (e instanceof HttpError) return json({ error: e.code }, e.status);
      if (e instanceof CryptoError) return json({ error: e.code }, 400);
      // Never log bodies or messages that could carry plaintext: name only.
      console.error("vault-error", (e as Error)?.name ?? "unknown");
      return json({ error: "internal" }, 500);
    }
  }

  private async readJson(req: Request): Promise<Record<string, unknown>> {
    try {
      const v = await req.json();
      if (v == null || typeof v !== "object" || Array.isArray(v)) throw new Error();
      return v as Record<string, unknown>;
    } catch {
      throw new HttpError(400, "bad-json");
    }
  }

  // ---- devices --------------------------------------------------------------------------------
  private upsertDevice(b: any) {
    const id = str(b.deviceId, "deviceId", 100);
    const platform = str(b.platform, "platform");
    const role = str(b.role, "role");
    if (!["android", "chrome-extension", "web"].includes(platform)) throw new HttpError(400, "bad-platform");
    if (!["interactive", "helper", "writer"].includes(role)) throw new HttpError(400, "bad-role");
    const fcmToken = optStr(b.fcmToken, "fcmToken", 4096);
    const now = Date.now();
    this.db
      .insert(devices)
      .values({ id, platform, role, fcmToken, createdAt: now, updatedAt: now })
      .onConflictDoUpdate({ target: devices.id, set: { platform, role, fcmToken, updatedAt: now } })
      .run();
    return { deviceId: id, platform, role, hasFcmToken: fcmToken != null };
  }

  // ---- tasks ----------------------------------------------------------------------------------
  private async putTask(b: any) {
    const id = str(b.id, "id", 100);
    const title = str(b.title, "title", 2000);
    const notes = optStr(b.notes, "notes");
    const amount = b.amountPaise == null ? null : int(b.amountPaise, "amountPaise");
    const status = str(b.status ?? "open", "status", 20);
    if (!["open", "done", "cancelled"].includes(status)) throw new HttpError(400, "bad-status");
    const dueAt = int(b.dueAt, "dueAt", 0);
    const grant = b.grant as { keys?: unknown } | undefined;
    return this.withKeys(`req:${crypto.randomUUID()}`, grant?.keys, async (keys) => {
      const k = this.key(keys, "tasks");
      const kid = dekKeyId("tasks");
      const encTitle = await encryptField(k, kid, "tasks", id, "title", title);
      const encNotes = notes == null ? null : await encryptField(k, kid, "tasks", id, "notes", notes);
      const encAmount = amount == null ? null : await encryptField(k, kid, "tasks", id, "amountPaise", String(amount));
      const now = Date.now();
      const seq =
        (this.db.select({ m: sql<number>`coalesce(max(${tasks.seq}), 0)` }).from(tasks).get()?.m ?? 0) + 1;
      this.db
        .insert(tasks)
        .values({ id, title: encTitle, notes: encNotes, amountPaise: encAmount, status, dueAt, createdAt: now, updatedAt: now, seq })
        .onConflictDoUpdate({
          target: tasks.id,
          set: { title: encTitle, notes: encNotes, amountPaise: encAmount, status, dueAt, updatedAt: now, seq },
        })
        .run();
      return { id, seq };
    });
  }

  private async decryptTasks(k: CryptoKey, rows: (typeof tasks.$inferSelect)[]): Promise<PlainTask[]> {
    const kid = dekKeyId("tasks");
    return Promise.all(
      rows.map(async (r) => ({
        id: r.id,
        title: await decryptField(k, kid, "tasks", r.id, "title", r.title),
        notes: r.notes == null ? null : await decryptField(k, kid, "tasks", r.id, "notes", r.notes),
        amountPaise:
          r.amountPaise == null ? null : Number(await decryptField(k, kid, "tasks", r.id, "amountPaise", r.amountPaise)),
        status: r.status,
        dueAt: r.dueAt,
      })),
    );
  }

  private async listTasks(b: any) {
    const grant = b.grant as { keys?: unknown } | undefined;
    return this.withKeys(`req:${crypto.randomUUID()}`, grant?.keys, async (keys) => {
      const rows = this.db.select().from(tasks).orderBy(asc(tasks.seq)).all();
      return this.decryptTasks(this.key(keys, "tasks"), rows);
    });
  }

  private async listSummaries(b: any) {
    const grant = b.grant as { keys?: unknown } | undefined;
    return this.withKeys(`req:${crypto.randomUUID()}`, grant?.keys, async (keys) => {
      const k = this.key(keys, "tasks");
      const rows = this.db.select().from(summaries).orderBy(asc(summaries.createdAt)).all();
      return Promise.all(
        rows.map(async (r) => ({
          id: r.id,
          jobId: r.jobId,
          createdAt: r.createdAt,
          body: await decryptField(k, dekKeyId("tasks"), "summaries", r.id, "body", r.body),
        })),
      );
    });
  }

  // ---- debug dump (spike only) ------------------------------------------------------------------
  private dump(): Record<string, Record<string, SqlStorageValue>[]> {
    const sqlS = this.ctx.storage.sql;
    const out: Record<string, Record<string, SqlStorageValue>[]> = {};
    const tables = sqlS
      .exec<{ name: string }>("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '_cf_%'")
      .toArray();
    for (const { name } of tables) {
      out[name] = sqlS.exec(`SELECT * FROM "${name.replace(/"/g, '""')}"`).toArray();
    }
    return out;
  }

  // ---- jobs -----------------------------------------------------------------------------------
  private async createJob(b: any) {
    const kind = str(b.kind, "kind", 64);
    if (!Array.isArray(b.categories) || b.categories.length === 0 || !b.categories.every(isCategory))
      throw new HttpError(400, "bad-categories");
    const categories = [...new Set(b.categories as Category[])].sort();
    const dueAt = int(b.dueAt, "dueAt", 0);
    const notAfter = b.notAfter == null || b.notAfter === 0 ? null : int(b.notAfter, "notAfter");
    const coalesceKey = optStr(b.coalesceKey, "coalesceKey", 200);
    if (coalesceKey) {
      const existing = this.db
        .select()
        .from(jobs)
        .where(and(eq(jobs.coalesceKey, coalesceKey), inArray(jobs.status, PENDING)))
        .get();
      if (existing) return this.jobView(existing);
    }
    const row = {
      id: `j_${crypto.randomUUID()}`,
      kind,
      categories: JSON.stringify(categories),
      dueAt,
      notAfter,
      coalesceKey,
      status: "scheduled" as JobStatus,
      attempts: 0,
      createdAt: Date.now(),
    };
    this.db.insert(jobs).values(row).run();
    await this.scheduleAlarm();
    return this.jobView(this.db.select().from(jobs).where(eq(jobs.id, row.id)).get()!);
  }

  private jobView(j: typeof jobs.$inferSelect) {
    return {
      id: j.id,
      kind: j.kind,
      categories: JSON.parse(j.categories) as Category[],
      dueAt: j.dueAt,
      notAfter: j.notAfter,
      coalesceKey: j.coalesceKey,
      status: j.status,
      attempts: j.attempts,
      resultCode: j.resultCode,
      createdAt: j.createdAt,
      doneAt: j.doneAt,
      readyAt: j.readyAt,
      wakeSentAt: j.wakeSentAt,
      grantedAt: j.grantedAt,
    };
  }

  private allJobs() {
    return this.db.select().from(jobs).orderBy(asc(jobs.createdAt)).all().map((j) => this.jobView(j));
  }

  /** Expire pending jobs past notAfter, recover expired leases, promote due jobs. Returns newly-ready count. */
  private sweep(now: number): number {
    this.db
      .update(jobs)
      .set({ status: "expired", doneAt: now, leaseUntil: null })
      .where(
        and(
          inArray(jobs.status, ["scheduled", "ready"]),
          isNotNull(jobs.notAfter),
          sql`${jobs.notAfter} < ${now}`,
        ),
      )
      .run();
    this.db
      .update(jobs)
      .set({ status: "ready", leaseUntil: null })
      .where(and(eq(jobs.status, "running"), sql`${jobs.leaseUntil} < ${now}`))
      .run();
    const promoted = this.db
      .update(jobs)
      .set({ status: "ready", readyAt: now })
      .where(and(eq(jobs.status, "scheduled"), lte(jobs.dueAt, now)))
      .returning({ id: jobs.id })
      .all();
    return promoted.length;
  }

  /** One alarm at the earliest pending deadline: a scheduled job's dueAt or a pending job's notAfter. */
  private async scheduleAlarm(): Promise<void> {
    const r = this.ctx.storage.sql
      .exec<{ due: number | null; exp: number | null }>(
        `SELECT (SELECT min(dueAt) FROM jobs WHERE status = 'scheduled') AS due,
                (SELECT min(notAfter) FROM jobs WHERE status IN ('scheduled','ready') AND notAfter IS NOT NULL) AS exp`,
      )
      .one();
    const candidates = [r?.due, r?.exp == null ? null : r.exp + 1].filter((x): x is number => x != null);
    if (candidates.length === 0) {
      await this.ctx.storage.deleteAlarm();
      return;
    }
    const at = Math.min(...candidates);
    const current = await this.ctx.storage.getAlarm();
    if (current !== at) await this.ctx.storage.setAlarm(at);
  }

  override async alarm(): Promise<void> {
    const now = Date.now();
    const promoted = this.sweep(now);
    if (promoted > 0) await this.wakeHelpers(now);
    await this.scheduleAlarm();
  }

  /** Content-free wake: exactly one {"type":"jobs-ready"} message per helper device with a token. */
  private async wakeHelpers(now: number): Promise<void> {
    if (this.fcm === undefined) {
      const sa = parseServiceAccount(this.env.FCM_SERVICE_ACCOUNT);
      this.fcm = sa ? new FcmSender(sa, (...a) => this.fetchImpl(...a)) : null;
    }
    if (!this.fcm) {
      // No FCM sender configured (pending owner approval): skip sending, still record wakeSentAt so
      // helpers that poll /jobs/ready have a reference time for their latency numbers.
      this.markWakeSent(now);
      return;
    }
    const helpers = this.db
      .select({ deviceId: devices.id, fcmToken: devices.fcmToken })
      .from(devices)
      .where(and(eq(devices.role, "helper"), isNotNull(devices.fcmToken)))
      .all() as { deviceId: string; fcmToken: string }[];
    if (helpers.length === 0) return;
    try {
      const results = await this.fcm.sendJobsReady(helpers, now);
      if (results.some((r) => r.status >= 200 && r.status < 300)) this.markWakeSent(now);
      for (const r of results) if (r.status >= 300) console.warn("fcm-send-status", r.status);
    } catch (e) {
      console.warn("fcm-error", (e as Error)?.message?.slice(0, 40));
    }
  }

  private markWakeSent(now: number): void {
    this.db
      .update(jobs)
      .set({ wakeSentAt: now })
      .where(and(eq(jobs.status, "ready"), sql`${jobs.wakeSentAt} IS NULL`))
      .run();
  }

  private async readyJobs() {
    this.sweep(Date.now());
    return this.db
      .select()
      .from(jobs)
      .where(eq(jobs.status, "ready"))
      .orderBy(asc(jobs.dueAt))
      .all()
      .map((j) => ({ id: j.id, kind: j.kind, categories: JSON.parse(j.categories) as Category[], dueAt: j.dueAt }));
  }

  private async grant(b: any) {
    const grantId = str(b.grantId, "grantId", 100);
    const deviceId = str(b.deviceId, "deviceId", 100);
    if (b.keys == null || typeof b.keys !== "object") throw new HttpError(400, "bad-keys");

    // Idempotency: the grant row is written before any await, so a concurrent duplicate sees it.
    const prior = this.db.select().from(grants).where(eq(grants.id, grantId)).get();
    if (prior) {
      for (const k of Object.keys(b.keys)) delete b.keys[k];
      return prior.results ? JSON.parse(prior.results) : [];
    }
    const now = Date.now();
    this.db.insert(grants).values({ id: grantId, deviceId, status: "running", createdAt: now }).run();

    const granted = new Set(Object.keys(b.keys));
    this.sweep(now);
    const runnable = this.db
      .select()
      .from(jobs)
      .where(eq(jobs.status, "ready"))
      .orderBy(asc(jobs.dueAt))
      .all()
      .filter((j) => (JSON.parse(j.categories) as string[]).every((c) => granted.has(c)));
    // Claim before awaiting so an interleaved grant cannot pick the same jobs.
    for (const j of runnable) {
      this.db
        .update(jobs)
        .set({ status: "running", attempts: j.attempts + 1, leaseUntil: now + LEASE_MS, grantedAt: now })
        .where(eq(jobs.id, j.id))
        .run();
    }

    const results: { id: string; status: JobStatus; resultCode: string | null }[] = [];
    try {
      await this.withKeys(`grant:${grantId}`, b.keys, async (keys) => {
        for (const j of runnable) {
          let status: JobStatus = "done";
          let resultCode = "ok";
          try {
            resultCode = await this.runJob(j, keys);
          } catch (e) {
            status = "failed";
            resultCode =
              e instanceof LlmError
                ? `llm-${e.status}`
                : e instanceof PiiBlockedError
                  ? "pii-blocked"
                  : e instanceof HttpError
                  ? e.code
                  : e instanceof CryptoError
                    ? e.code
                    : "error";
          }
          this.db
            .update(jobs)
            .set({ status, resultCode, doneAt: Date.now(), leaseUntil: null })
            .where(eq(jobs.id, j.id))
            .run();
          results.push({ id: j.id, status, resultCode });
        }
      });
    } catch (e) {
      // Bad keys: release the claimed jobs and forget the grant so the device can retry.
      for (const j of runnable)
        this.db.update(jobs).set({ status: "ready", leaseUntil: null }).where(eq(jobs.id, j.id)).run();
      this.db.delete(grants).where(eq(grants.id, grantId)).run();
      throw e;
    }
    this.db
      .update(grants)
      .set({ status: "done", results: JSON.stringify(results), doneAt: Date.now() })
      .where(eq(grants.id, grantId))
      .run();
    await this.scheduleAlarm();
    return results;
  }

  private async runJob(j: typeof jobs.$inferSelect, keys: KeyMap): Promise<string> {
    switch (j.kind) {
      case "nightly-summary":
        return this.nightlySummary(j, keys);
      case "wake-probe":
        // T10: measures device wake reliability. Proves the granted key is present, then drops it; no LLM call.
        this.key(keys, "tasks");
        return "ok";
      default:
        throw new HttpError(400, "unknown-kind");
    }
  }

  /** Decrypts today's open tasks (due by the end of the job's UTC day, or undated), summarises, stores encrypted. */
  private async nightlySummary(j: typeof jobs.$inferSelect, keys: KeyMap): Promise<string> {
    const k = this.key(keys, "tasks");
    const endOfDay = (Math.floor(j.dueAt / DAY_MS) + 1) * DAY_MS;
    const rows = this.db
      .select()
      .from(tasks)
      .where(and(eq(tasks.status, "open"), sql`${tasks.dueAt} < ${endOfDay}`))
      .orderBy(asc(tasks.dueAt))
      .all();
    const plain = await this.decryptTasks(k, rows);
    let text: string;
    if (plain.length === 0) {
      text = "No open tasks today.";
    } else {
      const apiKey = this.env.ANTHROPIC_API_KEY;
      if (!apiKey) throw new HttpError(500, "no-llm-key");
      text = await this.summarizer(plain, {
        fetch: (...a) => this.fetchImpl(...a),
        apiKey,
        model: SUMMARY_MODEL,
        record: (r) => {
          this.db
            .insert(llmCalls)
            .values({ id: `l_${crypto.randomUUID()}`, jobId: j.id, ...r, createdAt: Date.now() })
            .run();
        },
      });
    }
    const id = `s_${j.id}`;
    const body = await encryptField(k, dekKeyId("tasks"), "summaries", id, "body", text);
    this.db
      .insert(summaries)
      .values({ id, jobId: j.id, body, createdAt: Date.now() })
      .onConflictDoUpdate({ target: summaries.id, set: { body, createdAt: Date.now() } })
      .run();
    return plain.length === 0 ? "ok-empty" : "ok";
  }

  // ---- wake stats (AC4) -------------------------------------------------------------------------
  private recordWake(b: any) {
    const deviceId = str(b.deviceId, "deviceId", 100);
    const jobId = optStr(b.jobId, "jobId", 100);
    const job = jobId ? this.db.select().from(jobs).where(eq(jobs.id, jobId)).get() : undefined;
    const idle = optStr(b.deviceIdleState, "deviceIdleState", 10);
    const net = optStr(b.networkType, "networkType", 10);
    if (idle && !["doze", "idle", "active"].includes(idle)) throw new HttpError(400, "bad-deviceIdleState");
    if (net && !["wifi", "cell", "none"].includes(net)) throw new HttpError(400, "bad-networkType");
    const row = {
      id: `w_${crypto.randomUUID()}`,
      deviceId,
      jobId,
      wakeSentAt: job?.wakeSentAt ?? null,
      pushReceivedAt: b.pushReceivedAt == null ? null : int(b.pushReceivedAt, "pushReceivedAt"),
      grantSentAt: b.grantSentAt == null ? null : int(b.grantSentAt, "grantSentAt"),
      deviceIdleState: idle,
      networkType: net,
      createdAt: Date.now(),
    };
    this.db.insert(wakeStats).values(row).run();
    return { id: row.id, wakeSentAt: row.wakeSentAt };
  }

  private wakeStatsReport() {
    const now = Date.now();
    const rows = this.db.select().from(wakeStats).all();
    const byDevice = new Map<string, typeof rows>();
    for (const r of rows) byDevice.set(r.deviceId, [...(byDevice.get(r.deviceId) ?? []), r]);
    const devicesOut = [...byDevice.entries()].map(([deviceId, rs]) => ({
      deviceId,
      count: rs.length,
      pushLatencyMs: percentiles(
        rs.filter((r) => r.wakeSentAt != null && r.pushReceivedAt != null).map((r) => r.pushReceivedAt! - r.wakeSentAt!),
      ),
      grantLatencyMs: percentiles(
        rs.filter((r) => r.wakeSentAt != null && r.grantSentAt != null).map((r) => r.grantSentAt! - r.wakeSentAt!),
      ),
    }));
    const missed = this.db
      .select({ id: jobs.id, readyAt: jobs.readyAt, grantedAt: jobs.grantedAt })
      .from(jobs)
      .where(isNotNull(jobs.readyAt))
      .all()
      .filter((j) => (j.grantedAt ?? now) - j.readyAt! > MISSED_WAKE_MS);
    return { devices: devicesOut, missedWakes: { count: missed.length, jobIds: missed.map((m) => m.id) } };
  }
}
