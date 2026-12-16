// The engine's operations, shared by the worker (OPFS, the real path) and a main-thread variant
// (in-memory SQLite) that exists so DevTools CPU throttling, which only reaches pages, can be measured.
import sqlite3InitModule, { type Database, type SAHPoolUtil, type Sqlite3Static } from "@sqlite.org/sqlite-wasm";
import { Cache } from "./cache.ts";
import type { Seed } from "./schema.ts";

const DB_NAME = "/jarvis-cache.sqlite3";

export function makeOps(opts: { opfs: boolean }) {
  let sqlite3: Sqlite3Static | undefined;
  let pool: SAHPoolUtil | undefined;
  let db: Database | undefined;
  let cache: Cache | undefined;
  let vfs = "none";
  let vfsError: string | undefined;

  async function open(): Promise<{ vfs: string; vfsError?: string; sqlite: string; ms: number }> {
    const t0 = performance.now();
    sqlite3 ??= await sqlite3InitModule();
    if (!db) {
      try {
        if (!opts.opfs) throw new Error("main-thread mode");
        pool ??= await sqlite3.installOpfsSAHPoolVfs({ name: "jarvis-spike", initialCapacity: 6 });
        db = new pool.OpfsSAHPoolDb(DB_NAME);
        vfs = "opfs-sahpool";
      } catch (e) {
        // In-memory only (no persistence). Recorded so the bench shows which one ran.
        vfsError = e instanceof Error ? `${e.name}: ${e.message.slice(0, 120)}` : "unknown";
        db = new sqlite3.oo1.DB(":memory:", "c");
        vfs = opts.opfs ? "memory-fallback" : "memory-main-thread";
      }
      cache = new Cache(db);
    }
    return { vfs, vfsError, sqlite: sqlite3.version.libVersion, ms: performance.now() - t0 };
  }

  async function reset(): Promise<void> {
    db?.close();
    db = undefined;
    cache = undefined;
    if (pool) await pool.wipeFiles();
    await open();
  }

  function dbBytes(): number {
    return Number(db!.selectValue("PRAGMA page_count") ?? 0) * Number(db!.selectValue("PRAGMA page_size") ?? 0);
  }

  async function sync(url: string) {
    const t0 = performance.now();
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`seed-http-${res.status}`);
    const buf = await res.arrayBuffer();
    const t1 = performance.now();
    const seed = JSON.parse(new TextDecoder().decode(buf)) as Seed;
    const t2 = performance.now();
    const rows = cache!.ingest(seed);
    const t3 = performance.now();
    return {
      bytes: buf.byteLength,
      encodedBytes: Number(res.headers.get("content-length") ?? buf.byteLength),
      rows,
      fetchMs: t1 - t0,
      parseMs: t2 - t1,
      insertMs: t3 - t2,
      totalMs: t3 - t0,
      dbBytes: dbBytes(),
    };
  }

  return {
    open,
    reset,
    sync,
    setKey: (k: CryptoKey) => cache!.setKey(k),
    dropCaches: () => cache!.dropCaches(),
    buildIndex: () => cache!.buildIndex(),
    dropIndex: () => cache!.dropIndex(),
    counts: () => ({
      transactions: cache!.count("transactions"),
      focus_sessions: cache!.count("focus_sessions"),
      tasks: cache!.count("tasks"),
      today: cache!.meta("today"),
      userId: cache!.meta("userId"),
      dbBytes: dbBytes(),
      vfs,
    }),
    tool: (name: string, input: unknown) => cache!.runTool(name, input),
    /** Busy loop, to check whether CPU throttling reaches this thread. */
    spin: (iters: number) => {
      const t0 = performance.now();
      let x = 0;
      for (let i = 0; i < iters; i++) x = (x * 31 + i) | 0;
      return { ms: performance.now() - t0, x };
    },
  };
}

export type Ops = ReturnType<typeof makeOps>;
