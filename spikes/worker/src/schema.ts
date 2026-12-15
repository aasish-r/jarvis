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

export const schema = { devices, tasks, jobs, grants, summaries, wakeStats, llmCalls };
