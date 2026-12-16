// The sync payload ("seed") and the device cache schema. Plaintext columns follow crypto.md §2:
// ids, timestamps and status enums only. Merchant, category, amount, titles and notes are f1. ciphertexts
// under the row's record key (rk, wrapped w1. by the table's DEK).

export const USER_ID = "u_spike_meera";

export const CATEGORIES = [
  "food",
  "groceries",
  "transport",
  "utilities",
  "shopping",
  "entertainment",
  "health",
  "transfers",
  "rent",
] as const;
export type SpendCategory = (typeof CATEGORIES)[number];

export const TASK_STATUSES = ["open", "done", "cancelled"] as const;
export type TaskStatus = (typeof TASK_STATUSES)[number];

export interface SeedTransaction {
  id: string;
  occurredAt: number;
  rk: string;
  merchant: string;
  category: string;
  amountPaise: string;
  note: string | null;
}

export interface SeedFocusSession {
  id: string;
  startAt: number;
  endAt: number;
  rk: string;
  title: string;
}

export interface SeedTask {
  id: string;
  status: TaskStatus;
  dueAt: number;
  createdAt: number;
  updatedAt: number;
  rk: string;
  title: string;
  notes: string | null;
}

export interface Seed {
  meta: { userId: string; today: string; version: 1; counts: Record<string, number> };
  /** Wrapped DEKs: keyId -> w1. under the AMK. */
  keys: Record<string, string>;
  transactions: SeedTransaction[];
  focus_sessions: SeedFocusSession[];
  tasks: SeedTask[];
}

export const DAY_MS = 86_400_000;

/** "YYYY-MM-DD" (UTC) -> epoch ms at 00:00 UTC. */
export function dayStart(iso: string): number {
  const t = Date.parse(`${iso}T00:00:00Z`);
  if (!Number.isFinite(t) || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) throw new Error("bad-date");
  return t;
}

export function isoDay(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

export const SCHEMA_SQL = `
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS keys (key_id TEXT PRIMARY KEY, wrapped TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS transactions (
  id TEXT PRIMARY KEY, occurred_at INTEGER NOT NULL, rk TEXT NOT NULL,
  merchant TEXT NOT NULL, category TEXT NOT NULL, amount TEXT NOT NULL, note TEXT);
CREATE INDEX IF NOT EXISTS tx_time ON transactions(occurred_at);
CREATE TABLE IF NOT EXISTS focus_sessions (
  id TEXT PRIMARY KEY, start_at INTEGER NOT NULL, end_at INTEGER NOT NULL, rk TEXT NOT NULL, title TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS fs_time ON focus_sessions(start_at);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, status TEXT NOT NULL, due_at INTEGER NOT NULL, created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL, rk TEXT NOT NULL, title TEXT NOT NULL, notes TEXT);
CREATE INDEX IF NOT EXISTS tasks_status ON tasks(status, due_at);
CREATE TABLE IF NOT EXISTS local_index (name TEXT PRIMARY KEY, blob TEXT NOT NULL, built_at INTEGER NOT NULL);
`;
