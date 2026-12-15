// Drizzle schema for the UserVault Durable Object.
// Plaintext columns: ids, foreign keys, timestamps, status enums, seq, plus job metadata that
// api.md lists explicitly (kind, categories, coalesceKey, resultCode) and device routing data
// (platform, role, fcmToken). Every content column is TEXT holding an "f1." field ciphertext.
import { sql } from "drizzle-orm";
import { integer, sqliteTable, text, uniqueIndex, index } from "drizzle-orm/sqlite-core";

export const devices = sqliteTable("devices", {
  id: text("id").primaryKey(),
  platform: text("platform").notNull(),
  role: text("role").notNull(),
  fcmToken: text("fcmToken"),
  createdAt: integer("createdAt").notNull(),
  updatedAt: integer("updatedAt").notNull(),
});

export const tasks = sqliteTable("tasks", {
  id: text("id").primaryKey(),
  title: text("title").notNull(), // f1. ciphertext
  notes: text("notes"), // f1. ciphertext
  amountPaise: text("amountPaise"), // f1. ciphertext of the decimal string
  status: text("status").notNull(),
  dueAt: integer("dueAt").notNull(),
  createdAt: integer("createdAt").notNull(),
  updatedAt: integer("updatedAt").notNull(),
  seq: integer("seq").notNull(),
});

export const jobs = sqliteTable(
  "jobs",
  {
    id: text("id").primaryKey(),
    kind: text("kind").notNull(),
    categories: text("categories").notNull(), // JSON array of category names
    dueAt: integer("dueAt").notNull(),
    notAfter: integer("notAfter"),
    coalesceKey: text("coalesceKey"),
    status: text("status").notNull(),
    attempts: integer("attempts").notNull().default(0),
    leaseUntil: integer("leaseUntil"),
    resultCode: text("resultCode"),
    createdAt: integer("createdAt").notNull(),
    doneAt: integer("doneAt"),
    readyAt: integer("readyAt"),
    wakeSentAt: integer("wakeSentAt"),
    grantedAt: integer("grantedAt"),
  },
  (t) => [
    uniqueIndex("jobs_coalesce_pending")
      .on(t.coalesceKey)
      .where(sql`status in ('scheduled','ready','running')`),
    index("jobs_status_due").on(t.status, t.dueAt),
  ],
);

export const grants = sqliteTable("grants", {
  id: text("id").primaryKey(), // grantId
  deviceId: text("deviceId").notNull(),
  status: text("status").notNull(), // running | done
  results: text("results"), // JSON [{id,status,resultCode}] — ids and enums only
  createdAt: integer("createdAt").notNull(),
  doneAt: integer("doneAt"),
});

export const summaries = sqliteTable("summaries", {
  id: text("id").primaryKey(),
  jobId: text("jobId").notNull(),
  body: text("body").notNull(), // f1. ciphertext
  createdAt: integer("createdAt").notNull(),
});

export const wakeStats = sqliteTable("wake_stats", {
  id: text("id").primaryKey(),
  deviceId: text("deviceId").notNull(),
  jobId: text("jobId"),
  wakeSentAt: integer("wakeSentAt"),
  pushReceivedAt: integer("pushReceivedAt"),
  grantSentAt: integer("grantSentAt"),
  deviceIdleState: text("deviceIdleState"),
  networkType: text("networkType"),
  createdAt: integer("createdAt").notNull(),
});

// T8: per-LLM-call record. Counts and timings only, never content.
export const llmCalls = sqliteTable("llm_calls", {
  id: text("id").primaryKey(),
  jobId: text("jobId").notNull(),
  detectorHitsAfterMask: integer("detectorHitsAfterMask").notNull(),
  unresolvedPlaceholders: integer("unresolvedPlaceholders").notNull(),
  requestBytes: integer("requestBytes").notNull(),
  latencyMs: integer("latencyMs").notNull(),
  createdAt: integer("createdAt").notNull(),
});

// ---- T12: scoped grants (crypto.md §5, api.md "Scoped grants (v2)") ----------------------------
// v2 rows: every content column is an f1. ciphertext under the row's own record key (RK),
// keyId rk:<table>:<rowId>:1. `rk` holds that RK wrapped by DEK[tasks] (w1.) when a device wrote the
// row, or sealed to the user's public key (s1.) when the server created it during a job.
export const tasksV2 = sqliteTable("tasks_v2", {
  id: text("id").primaryKey(),
  title: text("title").notNull(), // f1. under rk:tasks:<id>:1
  notes: text("notes"), // f1.
  amountPaise: text("amountPaise"), // f1.
  rk: text("rk").notNull(), // w1.dek:tasks:1.…
  status: text("status").notNull(),
  dueAt: integer("dueAt").notNull(),
  createdAt: integer("createdAt").notNull(),
  updatedAt: integer("updatedAt").notNull(),
  seq: integer("seq").notNull(),
});

export const summariesV2 = sqliteTable("summaries_v2", {
  id: text("id").primaryKey(),
  jobId: text("jobId").notNull(),
  body: text("body").notNull(), // f1. under rk:summaries:<id>:1
  rk: text("rk").notNull(), // s1. sealed to the user's public key
  createdAt: integer("createdAt").notNull(),
});

/** The wake-probe record: one server-created row with no user content, so a probe grant has one RK to carry. */
export const probesV2 = sqliteTable("probes_v2", {
  id: text("id").primaryKey(),
  body: text("body").notNull(), // f1. under rk:probes:<id>:1
  rk: text("rk").notNull(), // s1.
  createdAt: integer("createdAt").notNull(),
});

/** The manifest a job asked for, frozen at the first GET so the grant is checked against what the device saw. */
export const jobManifests = sqliteTable("job_manifests", {
  jobId: text("jobId").primaryKey(),
  kind: text("kind").notNull(),
  refs: text("refs").notNull(), // JSON array of "<table>/<rowId>": ids only
  createdAt: integer("createdAt").notNull(),
});

export const schema = {
  devices, tasks, jobs, grants, summaries, wakeStats, llmCalls, tasksV2, summariesV2, probesV2, jobManifests,
};
