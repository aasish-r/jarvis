// The encrypted local cache and the on-device tools. Runs inside the engine worker (OPFS) and in Node
// tests (in-memory SQLite). Rows keep plaintext metadata for queries; content columns stay f1.
// ciphertext in SQLite and are decrypted only for the rows a tool needs, in memory.
import type { Database } from "@sqlite.org/sqlite-wasm";
import {
  AMK_ID,
  DEK_ID,
  type DekCategory,
  decryptField,
  encryptField,
  rkKeyId,
  rkWrappedKeyId,
  TABLE_CATEGORY,
  unwrapW1,
  wrapW1,
} from "./fieldcrypto.ts";
import { CATEGORIES, DAY_MS, dayStart, isoDay, SCHEMA_SQL, type Seed, TASK_STATUSES } from "./schema.ts";

export interface ToolStats {
  /** Rows selected by plaintext metadata. */
  rows: number;
  /** Record keys unwrapped (cache misses). */
  unwraps: number;
  /** Field ciphertexts decrypted (cache misses). */
  decrypts: number;
  /** SQLite time. */
  queryMs: number;
  /** WebCrypto time (unwrap + decrypt), wall clock. */
  cryptoMs: number;
  totalMs: number;
  /** Answered from the device-local index instead of per-record decryption. */
  indexed: boolean;
}

export interface ToolOutput {
  result: unknown;
  stats: ToolStats;
}

export interface SyncStats {
  rows: number;
  parseMs: number;
  insertMs: number;
}

type Row = Record<string, string | number | null>;

const now = () => performance.now();
const CHUNK = 256;

const rupees = (p: number) => (p / 100).toFixed(2);

function spendResult(
  category: string,
  input: { from: string; to: string },
  n: number,
  total: number,
  byMerchant: Map<string, number>,
  byCategory: Map<string, number>,
) {
  return {
    category,
    from: input.from,
    to: input.to,
    currency: "INR",
    transactions: n,
    total: rupees(total),
    topMerchants: [...byMerchant]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 5)
      .map(([merchant, p]) => ({ merchant, total: rupees(p) })),
    ...(category === "all" ? { byCategory: Object.fromEntries([...byCategory].map(([c, p]) => [c, rupees(p)])) } : {}),
  };
}

export class Cache {
  private amk: CryptoKey | null = null;
  private userId = "";
  private deks = new Map<DekCategory, CryptoKey>();
  private rks = new Map<string, CryptoKey>();
  /** Decrypted values for this session only (memory, never persisted). */
  private plain = new Map<string, string>();
  private stats!: ToolStats;
  /** Device-local index of transactions (id, time, category, paise, merchant), decrypted in memory. */
  private index: [string, number, string, number, string][] | null = null;

  constructor(readonly db: Database) {
    db.exec(SCHEMA_SQL);
  }

  // ---- sync ------------------------------------------------------------------------------------
  count(table: "transactions" | "focus_sessions" | "tasks"): number {
    return Number(this.db.selectValue(`SELECT count(*) FROM ${table}`) ?? 0);
  }

  meta(k: string): string | undefined {
    return this.db.selectValue("SELECT v FROM meta WHERE k = ?", [k]) as string | undefined;
  }

  /** Store a parsed sync payload. One transaction, prepared statements. */
  ingest(seed: Seed): number {
    const db = this.db;
    let rows = 0;
    this.index = null;
    db.transaction(() => {
      db.exec("DELETE FROM local_index"); // rebuilt from the new rows
      const meta = db.prepare("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)");
      for (const [k, v] of [
        ["userId", seed.meta.userId],
        ["today", seed.meta.today],
      ]) meta.bind([k!, v!]).stepReset();
      meta.finalize();
      const keys = db.prepare("INSERT OR REPLACE INTO keys (key_id, wrapped) VALUES (?, ?)");
      for (const [k, v] of Object.entries(seed.keys)) keys.bind([k, v]).stepReset();
      keys.finalize();
      const tx = db.prepare(
        "INSERT OR REPLACE INTO transactions (id, occurred_at, rk, merchant, category, amount, note) VALUES (?, ?, ?, ?, ?, ?, ?)",
      );
      for (const t of seed.transactions) {
        tx.bind([t.id, t.occurredAt, t.rk, t.merchant, t.category, t.amountPaise, t.note]).stepReset();
        rows++;
      }
      tx.finalize();
      const fs = db.prepare("INSERT OR REPLACE INTO focus_sessions (id, start_at, end_at, rk, title) VALUES (?, ?, ?, ?, ?)");
      for (const f of seed.focus_sessions) {
        fs.bind([f.id, f.startAt, f.endAt, f.rk, f.title]).stepReset();
        rows++;
      }
      fs.finalize();
      const tk = db.prepare(
        "INSERT OR REPLACE INTO tasks (id, status, due_at, created_at, updated_at, rk, title, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
      );
      for (const t of seed.tasks) {
        tk.bind([t.id, t.status, t.dueAt, t.createdAt, t.updatedAt, t.rk, t.title, t.notes]).stepReset();
        rows++;
      }
      tk.finalize();
    });
    return rows;
  }

  // ---- keys ------------------------------------------------------------------------------------
  /** Hand the cache the AMK (non-extractable, usage unwrapKey). DEKs are unwrapped on first use. */
  setKey(amk: CryptoKey): void {
    if (amk.extractable) throw new Error("amk-must-be-non-extractable");
    this.amk = amk;
    this.userId = this.meta("userId") ?? "";
    this.deks.clear();
    this.rks.clear();
    this.plain.clear();
  }

  /** Forget decrypted values, record keys and the in-memory index (to measure cold queries). DEKs stay. */
  dropCaches(): void {
    this.rks.clear();
    this.plain.clear();
    this.index = null;
  }

  /** Delete the stored index (to measure the per-record path). */
  dropIndex(): void {
    this.db.exec("DELETE FROM local_index");
    this.index = null;
  }

  // ---- device-local index ----------------------------------------------------------------------
  // Category and amount are ciphertext under per-record keys, so an aggregate over a year costs one
  // unwrap per row plus a decrypt per column. The index trades that for one blob: every transaction's
  // (id, time, category, amount, merchant), encrypted as one f1. value under a device-only key
  // ("idx:local:1", random, wrapped w1. by the AMK). It never leaves the device and is rebuilt after sync.
  private async indexKey(): Promise<CryptoKey> {
    if (!this.amk) throw new Error("locked");
    const id = "idx:local:1";
    let wrapped = this.db.selectValue("SELECT wrapped FROM keys WHERE key_id = ?", [id]) as string | undefined;
    if (!wrapped) {
      const fresh = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt", "decrypt"]);
      wrapped = await wrapW1(this.amk, AMK_ID, this.userId, id, fresh);
      this.db.exec({ sql: "INSERT OR REPLACE INTO keys (key_id, wrapped) VALUES (?, ?)", bind: [id, wrapped] });
    }
    return unwrapW1(this.amk, AMK_ID, this.userId, id, wrapped, ["encrypt", "decrypt"]);
  }

  /** Decrypt every transaction once (per-record path) and store the index blob. */
  async buildIndex(): Promise<{ ms: number; rows: number; blobBytes: number }> {
    const t0 = this.begin();
    const rows = this.select("SELECT id, rk, occurred_at, category, amount, merchant FROM transactions ORDER BY occurred_at", []);
    const vals = await this.decrypt("transactions", rows, ["category", "amount", "merchant"]);
    const index = rows.map((r, i) => [String(r.id), Number(r.occurred_at), vals[i]!.category!, Number(vals[i]!.amount), vals[i]!.merchant!] as [string, number, string, number, string]);
    const blob = await encryptField(await this.indexKey(), "idx:local:1", "local_index", "transactions", "blob", JSON.stringify(index));
    this.db.exec({ sql: "INSERT OR REPLACE INTO local_index (name, blob, built_at) VALUES (?, ?, ?)", bind: ["transactions", blob, Date.now()] });
    this.index = index;
    return { ms: now() - t0, rows: index.length, blobBytes: blob.length };
  }

  private async loadIndex(): Promise<boolean> {
    if (this.index) return true;
    const blob = this.db.selectValue("SELECT blob FROM local_index WHERE name = 'transactions'") as string | undefined;
    if (!blob) return false;
    const t0 = now();
    const json = await decryptField(await this.indexKey(), "idx:local:1", "local_index", "transactions", "blob", blob);
    this.stats.decrypts++;
    this.stats.cryptoMs += now() - t0;
    this.index = JSON.parse(json);
    return true;
  }

  private async dek(c: DekCategory): Promise<CryptoKey> {
    const hit = this.deks.get(c);
    if (hit) return hit;
    if (!this.amk) throw new Error("locked");
    const wrapped = this.db.selectValue("SELECT wrapped FROM keys WHERE key_id = ?", [DEK_ID[c]]) as string | undefined;
    if (!wrapped) throw new Error("no-dek");
    const k = await unwrapW1(this.amk, AMK_ID, this.userId, DEK_ID[c], wrapped, ["unwrapKey"]);
    this.deks.set(c, k);
    return k;
  }

  private async rk(table: string, id: string, wrapped: string): Promise<CryptoKey> {
    const ref = `${table}/${id}`;
    const hit = this.rks.get(ref);
    if (hit) return hit;
    const c = TABLE_CATEGORY[table]!;
    const k = await unwrapW1(await this.dek(c), DEK_ID[c], this.userId, rkWrappedKeyId(table, id), wrapped, ["decrypt"]);
    this.stats.unwraps++;
    this.rks.set(ref, k);
    return k;
  }

  /** Decrypt `columns` of `rows` (null columns stay null), CHUNK rows at a time in parallel. */
  private async decrypt(table: string, rows: Row[], columns: string[]): Promise<Record<string, string | null>[]> {
    const t0 = now();
    const out: Record<string, string | null>[] = new Array(rows.length);
    for (let i = 0; i < rows.length; i += CHUNK) {
      await Promise.all(
        rows.slice(i, i + CHUNK).map(async (r, j) => {
          const id = String(r.id);
          const o: Record<string, string | null> = {};
          for (const col of columns) {
            const stored = r[col];
            if (stored === null || stored === undefined) {
              o[col] = null;
              continue;
            }
            const ck = `${table}/${id}/${col}`;
            let v = this.plain.get(ck);
            if (v === undefined) {
              const key = await this.rk(table, id, String(r.rk));
              v = await decryptField(key, rkKeyId(table, id), table, id, col, String(stored));
              this.stats.decrypts++;
              this.plain.set(ck, v);
            }
            o[col] = v;
          }
          out[i + j] = o;
        }),
      );
    }
    this.stats.cryptoMs += now() - t0;
    return out;
  }

  private select(sql: string, bind: (string | number)[]): Row[] {
    const t0 = now();
    const rows = this.db.selectObjects(sql, bind) as Row[];
    this.stats.queryMs += now() - t0;
    this.stats.rows += rows.length;
    return rows;
  }

  private begin(): number {
    this.stats = { rows: 0, unwraps: 0, decrypts: 0, queryMs: 0, cryptoMs: 0, totalMs: 0, indexed: false };
    return now();
  }

  private end(t0: number, result: unknown): ToolOutput {
    this.stats.totalMs = now() - t0;
    return { result, stats: this.stats };
  }

  // ---- tools -----------------------------------------------------------------------------------
  /** Net spend (refunds negative) for one category or "all", in a date range (inclusive, UTC days). */
  async spending(input: { category?: string; from: string; to: string }): Promise<ToolOutput> {
    const t0 = this.begin();
    const category = (input.category ?? "all").toLowerCase();
    if (category !== "all" && !(CATEGORIES as readonly string[]).includes(category)) {
      return this.end(t0, { error: "unknown category", categories: CATEGORIES });
    }
    const from = dayStart(input.from);
    const to = dayStart(input.to) + DAY_MS;
    if (await this.loadIndex()) return this.end(t0, this.spendingFromIndex(category, from, to, input));
    const rows = this.select("SELECT id, rk, category, amount, merchant FROM transactions WHERE occurred_at >= ? AND occurred_at < ?", [
      from,
      to,
    ]);
    // Category is ciphertext: every row in range needs its category decrypted (cached after the first query).
    const cats = await this.decrypt("transactions", rows, ["category"]);
    const matching = category === "all" ? rows : rows.filter((_, i) => cats[i]!.category === category);
    const vals = await this.decrypt("transactions", matching, ["amount", "merchant"]);
    let total = 0;
    const byMerchant = new Map<string, number>();
    const byCategory = new Map<string, number>();
    vals.forEach((v, i) => {
      const paise = Number(v.amount);
      total += paise;
      byMerchant.set(v.merchant!, (byMerchant.get(v.merchant!) ?? 0) + paise);
      if (category === "all") {
        const c = cats[i]!.category!; // matching === rows here
        byCategory.set(c, (byCategory.get(c) ?? 0) + paise);
      }
    });
    return this.end(t0, spendResult(category, input, matching.length, total, byMerchant, byCategory));
  }

  private spendingFromIndex(category: string, from: number, to: number, input: { from: string; to: string }) {
    this.stats.indexed = true;
    let total = 0;
    let n = 0;
    const byMerchant = new Map<string, number>();
    const byCategory = new Map<string, number>();
    for (const [, at, c, paise, merchant] of this.index!) {
      if (at < from || at >= to) continue;
      this.stats.rows++;
      if (category !== "all" && c !== category) continue;
      n++;
      total += paise;
      byMerchant.set(merchant, (byMerchant.get(merchant) ?? 0) + paise);
      byCategory.set(c, (byCategory.get(c) ?? 0) + paise);
    }
    return spendResult(category, input, n, total, byMerchant, byCategory);
  }

  /** Focus time in a date range. Duration comes from plaintext start/end; titles are decrypted. */
  async focusSessions(input: { from: string; to: string }): Promise<ToolOutput> {
    const t0 = this.begin();
    const from = dayStart(input.from);
    const to = dayStart(input.to) + DAY_MS;
    const rows = this.select("SELECT id, rk, title, start_at, end_at FROM focus_sessions WHERE start_at >= ? AND start_at < ? ORDER BY start_at", [
      from,
      to,
    ]);
    const titles = await this.decrypt("focus_sessions", rows, ["title"]);
    const byTitle = new Map<string, number>();
    let minutes = 0;
    rows.forEach((r, i) => {
      const m = Math.round((Number(r.end_at) - Number(r.start_at)) / 60_000);
      minutes += m;
      byTitle.set(titles[i]!.title!, (byTitle.get(titles[i]!.title!) ?? 0) + m);
    });
    return this.end(t0, {
      from: input.from,
      to: input.to,
      sessions: rows.length,
      totalMinutes: minutes,
      hours: Math.round((minutes / 60) * 10) / 10,
      top: [...byTitle]
        .sort((a, b) => b[1] - a[1])
        .slice(0, 5)
        .map(([title, m]) => ({ title, minutes: m })),
    });
  }

  /** Tasks by status: total count (plaintext) and the next `limit` by due date, decrypted. */
  async tasks(input: { status: string; limit?: number }): Promise<ToolOutput> {
    const t0 = this.begin();
    if (!(TASK_STATUSES as readonly string[]).includes(input.status)) return this.end(t0, { error: "unknown status", statuses: TASK_STATUSES });
    const limit = Math.max(1, Math.min(50, Math.floor(input.limit ?? 10)));
    const total = Number(this.db.selectValue("SELECT count(*) FROM tasks WHERE status = ?", [input.status]) ?? 0);
    const rows = this.select("SELECT id, rk, title, notes, due_at FROM tasks WHERE status = ? ORDER BY due_at LIMIT ?", [input.status, limit]);
    const vals = await this.decrypt("tasks", rows, ["title", "notes"]);
    return this.end(t0, {
      status: input.status,
      total,
      shown: rows.map((r, i) => ({ title: vals[i]!.title, notes: vals[i]!.notes, due: isoDay(Number(r.due_at)) })),
    });
  }

  async runTool(name: string, input: any): Promise<ToolOutput> {
    switch (name) {
      case "spending":
        return this.spending(input);
      case "focus_sessions":
        return this.focusSessions(input);
      case "tasks":
        return this.tasks(input);
      default:
        throw new Error("unknown-tool");
    }
  }
}
