// Hand-written migration bundle in the shape drizzle-orm/durable-sqlite/migrator expects
// (what `drizzle-kit generate --driver durable-sqlite` emits as migrations.js). Hand-written so the
// spike needs no .sql module rule; keep it in step with schema.ts.
const m0000 = `CREATE TABLE devices (
  id TEXT PRIMARY KEY NOT NULL,
  platform TEXT NOT NULL,
  role TEXT NOT NULL,
  fcmToken TEXT,
  createdAt INTEGER NOT NULL,
  updatedAt INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE tasks (
  id TEXT PRIMARY KEY NOT NULL,
  title TEXT NOT NULL,
  notes TEXT,
  amountPaise TEXT,
  status TEXT NOT NULL,
  dueAt INTEGER NOT NULL,
  createdAt INTEGER NOT NULL,
  updatedAt INTEGER NOT NULL,
  seq INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE jobs (
  id TEXT PRIMARY KEY NOT NULL,
  kind TEXT NOT NULL,
  categories TEXT NOT NULL,
  dueAt INTEGER NOT NULL,
  notAfter INTEGER,
  coalesceKey TEXT,
  status TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  leaseUntil INTEGER,
  resultCode TEXT,
  createdAt INTEGER NOT NULL,
  doneAt INTEGER,
  readyAt INTEGER,
  wakeSentAt INTEGER,
  grantedAt INTEGER
);
--> statement-breakpoint
CREATE UNIQUE INDEX jobs_coalesce_pending ON jobs (coalesceKey) WHERE status in ('scheduled','ready','running');
--> statement-breakpoint
CREATE INDEX jobs_status_due ON jobs (status, dueAt);
--> statement-breakpoint
CREATE TABLE grants (
  id TEXT PRIMARY KEY NOT NULL,
  deviceId TEXT NOT NULL,
  status TEXT NOT NULL,
  results TEXT,
  createdAt INTEGER NOT NULL,
  doneAt INTEGER
);
--> statement-breakpoint
CREATE TABLE summaries (
  id TEXT PRIMARY KEY NOT NULL,
  jobId TEXT NOT NULL,
  body TEXT NOT NULL,
  createdAt INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE wake_stats (
  id TEXT PRIMARY KEY NOT NULL,
  deviceId TEXT NOT NULL,
  jobId TEXT,
  wakeSentAt INTEGER,
  pushReceivedAt INTEGER,
  grantSentAt INTEGER,
  deviceIdleState TEXT,
  networkType TEXT,
  createdAt INTEGER NOT NULL
);`;

// T8: one content-free record per LLM call (counts, bytes and timings only).
const m0001 = `CREATE TABLE llm_calls (
  id TEXT PRIMARY KEY NOT NULL,
  jobId TEXT NOT NULL,
  detectorHitsAfterMask INTEGER NOT NULL,
  unresolvedPlaceholders INTEGER NOT NULL,
  requestBytes INTEGER NOT NULL,
  latencyMs INTEGER NOT NULL,
  createdAt INTEGER NOT NULL
);`;

// T12: v2 scoped grants. Content under per-record keys; the manifest table holds ids only.
const m0002 = `CREATE TABLE tasks_v2 (
  id TEXT PRIMARY KEY NOT NULL,
  title TEXT NOT NULL,
  notes TEXT,
  amountPaise TEXT,
  rk TEXT NOT NULL,
  status TEXT NOT NULL,
  dueAt INTEGER NOT NULL,
  createdAt INTEGER NOT NULL,
  updatedAt INTEGER NOT NULL,
  seq INTEGER NOT NULL
);
--> statement-breakpoint
CREATE INDEX tasks_v2_due ON tasks_v2 (dueAt);
--> statement-breakpoint
CREATE INDEX tasks_v2_updated ON tasks_v2 (updatedAt);
--> statement-breakpoint
CREATE TABLE summaries_v2 (
  id TEXT PRIMARY KEY NOT NULL,
  jobId TEXT NOT NULL,
  body TEXT NOT NULL,
  rk TEXT NOT NULL,
  createdAt INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE probes_v2 (
  id TEXT PRIMARY KEY NOT NULL,
  body TEXT NOT NULL,
  rk TEXT NOT NULL,
  createdAt INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE job_manifests (
  jobId TEXT PRIMARY KEY NOT NULL,
  kind TEXT NOT NULL,
  refs TEXT NOT NULL,
  createdAt INTEGER NOT NULL
);`;

export default {
  journal: {
    entries: [
      { idx: 0, when: 1765756800000, tag: "0000_init", breakpoints: true },
      { idx: 1, when: 1765843200000, tag: "0001_llm_calls", breakpoints: true },
      { idx: 2, when: 1765929600000, tag: "0002_scoped_grants", breakpoints: true },
    ],
  },
  migrations: { m0000, m0001, m0002 },
};
