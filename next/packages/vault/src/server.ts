// The server half of a keep: one store per vault id holding locked records and one public key.
// It runs inside a Durable Object in production and over node:sqlite in tests, through `KeepHost`.
// It never logs, never sees a key that opens a record, and cannot sign a request itself.
import { concat, sameBytes, sha256, unb64u, utf8 } from "./bytes.ts";
import { checkProof, readProof, STAND_IN_KEY, VAULT_ID, vaultIdFor, WINDOW_MS } from "./keys.ts";
import { MAX_BODY } from "./seal.ts";
import type { LockedRecord } from "./types.ts";

export const LIMITS = {
  records: 2000,
  /** Bytes of locked bodies, all records together. */
  total: 4 * 1024 * 1024,
  /** One request's body. */
  request: 2 * 1024 * 1024,
  /** Records in one push. */
  push: 100,
  /** Records and bytes in one page of a pull. */
  page: 500,
  pageBytes: 1024 * 1024,
  /** Requests a minute, per vault. */
  rate: 120,
  /** A keep nobody opens for this long is deleted. */
  idle: 365 * 24 * 3600_000,
};
const DAY = 24 * 3600_000;
const RECORD_ID = /^[A-Za-z0-9_-]{22}$/;

type Value = string | number | null;
/** The slice of Durable Object SQL storage this needs. `ctx.storage.sql` fits it. */
export interface Sql {
  exec(query: string, ...bindings: Value[]): { toArray(): unknown[] };
}

export interface KeepHost {
  sql: Sql;
  /** Runs `fn` atomically. In a Durable Object: `ctx.storage.transactionSync`. */
  transaction<T>(fn: () => T): T;
  /** Comma separated invite codes. Empty or absent: nobody can make a keep. */
  invites: () => string | undefined;
  setAlarm(at: number): unknown;
  /** Forget everything: tables, rows and the alarm. */
  deleteAll(): Promise<unknown>;
  now?: () => number;
  /** Wrong invites from the address this request came from, counted for minutes. Absent: not counted. */
  guard?: (req: Request) => { blocked(): Promise<boolean>; missed(): Promise<void> };
  /** Count one keep made with this invite code. "today" or "ever" when its daily or total cap is used up. */
  admit?: (invite: string) => Promise<"ok" | "today" | "ever">;
}

/** Invite codes shorter than this are refused unless the request is to localhost: they could be guessed. */
export const MIN_INVITE = 16;
const LOCAL = new Set(["localhost", "127.0.0.1", "[::1]"]);
export const isLocal = (url: string): boolean => LOCAL.has(new URL(url).hostname);

export interface KeepServer {
  fetch(req: Request): Promise<Response>;
  alarm(): Promise<void>;
}

const json = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
// One answer for "no such keep", "wrong code" and "seen this request before", so none can be told apart.
const unknown = () => json(404, { error: "unknown" });

function decodedSize(b64: string): number {
  return Math.floor((b64.length * 3) / 4);
}

/** The invite code that matches, or null. Codes shorter than `MIN_INVITE` match only on localhost. */
async function inviteOk(given: unknown, list: string | undefined, local: boolean): Promise<string | null> {
  const codes = (list ?? "")
    .split(",")
    .map((c) => c.trim())
    .filter((c) => c && (local || c.length >= MIN_INVITE));
  if (typeof given !== "string" || codes.length === 0) return null;
  // Compare hashes so neither the length nor the first wrong character shows in the timing.
  const g = await sha256(utf8(given));
  let hit: string | null = null;
  for (const c of codes) if (sameBytes(g, await sha256(utf8(c)))) hit = c;
  return hit;
}

/** The body, or null as soon as it passes `cap` bytes, without reading the rest. */
async function readCapped(req: Request, cap: number): Promise<Uint8Array<ArrayBuffer> | null> {
  if (Number(req.headers.get("content-length") ?? 0) > cap) return null;
  if (!req.body) return new Uint8Array(0);
  const reader = req.body.getReader();
  const parts: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > cap) {
      await reader.cancel();
      return null;
    }
    parts.push(value);
  }
  return concat(...parts);
}

interface Push {
  id: string;
  gone: boolean;
  body: string;
  base: number;
}

function readPush(raw: unknown): Push[] | null {
  const list = (raw as { records?: unknown })?.records;
  if (!Array.isArray(list) || list.length === 0 || list.length > LIMITS.push) return null;
  const seen = new Set<string>();
  const out: Push[] = [];
  for (const r of list as Record<string, unknown>[]) {
    const { id, gone, body, base } = r ?? {};
    if (typeof id !== "string" || !RECORD_ID.test(id) || seen.has(id)) return null;
    if (typeof gone !== "boolean" || typeof base !== "number" || !Number.isSafeInteger(base) || base < 0) return null;
    if (typeof body !== "string" || body.length === 0 || decodedSize(body) > MAX_BODY) return null;
    try {
      unb64u(body);
    } catch {
      return null;
    }
    seen.add(id);
    out.push({ id, gone, body, base });
  }
  return out;
}

export function createKeepServer(host: KeepHost): KeepServer {
  const now = host.now ?? Date.now;
  const sql = host.sql;
  let recent: number[] = [];

  const rows = <T>(q: string, ...b: Value[]) => sql.exec(q, ...b).toArray() as T[];
  const meta = (k: string): string | null => rows<{ v: string }>("SELECT v FROM meta WHERE k = ?", k)[0]?.v ?? null;
  const setMeta = (k: string, v: Value) => sql.exec("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", k, v);
  // Reading sqlite_master writes nothing, so a guessed vault id never leaves a trace behind.
  const table = (name: string) =>
    rows<{ name: string }>("SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", name).length > 0;
  const exists = () => table("meta") && meta("key") !== null;
  /** A nonce this vault has seen, even if it was deleted since: a deleted keep keeps its nonces for minutes. */
  const replayed = (nonce: string) =>
    table("seen") &&
    rows("SELECT nonce FROM seen WHERE nonce = ? AND at >= ?", nonce, now() - 2 * WINDOW_MS).length > 0;
  /** When this vault was deleted, if it was in the last few minutes. */
  const deletedAt = (): number | null =>
    table("gone") ? Number(rows<{ at: number }>("SELECT at FROM gone")[0]?.at ?? 0) : null;

  function make(vault: string, key: string, at: number) {
    sql.exec("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)");
    sql.exec(
      "CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, seq INTEGER NOT NULL, gone INTEGER NOT NULL, body TEXT NOT NULL)",
    );
    sql.exec("CREATE INDEX IF NOT EXISTS records_seq ON records (seq)");
    sql.exec("CREATE TABLE IF NOT EXISTS seen (nonce TEXT PRIMARY KEY, at INTEGER NOT NULL)");
    sql.exec("DROP TABLE IF EXISTS gone");
    setMeta("vault", vault);
    setMeta("key", key);
    setMeta("seq", 0);
    setMeta("touched", at);
  }

  /** Notes that the keep is in use, at most once a day. True when the deletion alarm should move. */
  function touch(at: number): boolean {
    if (at - Number(meta("touched") ?? 0) < DAY) return false;
    setMeta("touched", at);
    return true;
  }

  function busy(at: number): boolean {
    recent = recent.filter((t) => at - t < 60_000);
    if (recent.length >= LIMITS.rate) return true;
    recent.push(at);
    return false;
  }

  async function handle(req: Request): Promise<Response> {
    const at = now();
    if (busy(at)) return json(429, { error: "busy" });
    const url = new URL(req.url);
    const m = /^\/api\/vault\/([A-Za-z0-9_-]+)(\/records)?$/.exec(url.pathname);
    const vault = m?.[1] ?? "";
    const route = `${req.method} ${m?.[2] ? "records" : "vault"}`;
    if (!m || !VAULT_ID.test(vault) || !["PUT vault", "DELETE vault", "GET records", "POST records"].includes(route)) {
      return unknown();
    }
    const body = await readCapped(req, LIMITS.request);
    if (!body) return json(413, { error: "full" });
    const proof = readProof(req.headers.get("authorization"));
    if (!proof) return unknown();

    const had = exists();
    let parsed: unknown = null;
    if (body.length > 0) {
      try {
        parsed = JSON.parse(new TextDecoder().decode(body));
      } catch {
        return unknown();
      }
    }
    // Whose signature to check. A keep that doesn't exist yet can only be made by a key whose own
    // hash is the vault id, so nobody can claim an id they didn't derive.
    let key = STAND_IN_KEY;
    let fresh = false;
    if (had) {
      if (meta("vault") !== vault) return unknown();
      key = unb64u(meta("key") as string);
    } else if (route === "PUT vault") {
      const offered = (parsed as { key?: unknown })?.key;
      try {
        const raw = unb64u(typeof offered === "string" ? offered : "");
        if (raw.length === 32 && (await vaultIdFor(raw)) === vault) {
          key = raw;
          fresh = true;
        }
      } catch {}
    }
    const path = url.pathname + url.search;
    const signed = await checkProof(key, req.method, path, body, proof);
    if (!signed || (!had && !fresh)) return unknown();
    // Only the holder of the code gets this far, so telling them the server's time leaks nothing.
    if (Math.abs(at - proof.ts) > WINDOW_MS) return json(401, { error: "clock", now: at });

    if (!had) {
      // A keep deleted minutes ago keeps its nonces and the time it went, so a create played again, or one
      // signed before the delete, brings nothing back.
      const gone = deletedAt();
      if (replayed(proof.nonce) || (gone !== null && proof.ts <= gone)) return unknown();
      const given = (parsed as { invite?: unknown })?.invite;
      const guard = typeof given === "string" ? host.guard?.(req) : undefined;
      // Too many wrong invites from this address lately: wait, whatever this one is, so guessing gets nowhere.
      if (guard && (await guard.blocked())) return json(429, { error: "busy" });
      const invite = await inviteOk(given, host.invites(), isLocal(req.url));
      if (!invite) {
        await guard?.missed();
        return json(403, { error: "invite" });
      }
      const admitted = host.admit ? await host.admit(invite) : "ok";
      if (admitted === "today") return json(429, { error: "busy" });
      if (admitted === "ever") return json(403, { error: "invite" });
      host.transaction(() => {
        make(vault, (parsed as { key: string }).key, at);
        sql.exec("INSERT INTO seen (nonce, at) VALUES (?, ?)", proof.nonce, at);
      });
      await host.setAlarm(at + LIMITS.idle);
      return json(201, { seq: 0 });
    }

    if (route === "DELETE vault") {
      // Records, key and meta go at once. What stays, for a few minutes, is a tombstone: the time of the
      // delete and the nonces already seen, so neither this delete nor an earlier create can be played again.
      const done = host.transaction(() => {
        sql.exec("DELETE FROM seen WHERE at < ?", at - 2 * WINDOW_MS);
        if (rows("SELECT nonce FROM seen WHERE nonce = ?", proof.nonce).length > 0) return false;
        sql.exec("INSERT INTO seen (nonce, at) VALUES (?, ?)", proof.nonce, at);
        sql.exec("DROP TABLE IF EXISTS records");
        sql.exec("DROP TABLE IF EXISTS meta");
        sql.exec("CREATE TABLE IF NOT EXISTS gone (at INTEGER NOT NULL)");
        sql.exec("INSERT INTO gone (at) VALUES (?)", at);
        return true;
      });
      if (!done) return unknown();
      await host.setAlarm(at + 2 * WINDOW_MS);
      return json(200, { ok: true });
    }

    let push: Push[] | null = null;
    if (route === "POST records") {
      push = readPush(parsed);
      if (!push) return json(400, { error: "bad" });
    }
    let since = 0;
    if (route === "GET records") {
      since = Number(url.searchParams.get("since") ?? "0");
      if (!Number.isSafeInteger(since) || since < 0) return json(400, { error: "bad" });
    }

    // Everything from here is synchronous inside one transaction, so two requests can't interleave.
    let moveAlarm = false;
    const res = host.transaction(() => {
      sql.exec("DELETE FROM seen WHERE at < ?", at - 2 * WINDOW_MS);
      if (rows("SELECT nonce FROM seen WHERE nonce = ?", proof.nonce).length > 0) return unknown();
      sql.exec("INSERT INTO seen (nonce, at) VALUES (?, ?)", proof.nonce, at);
      moveAlarm = touch(at);
      const seq = Number(meta("seq"));
      if (route === "PUT vault") return json(200, { seq });
      if (route === "GET records") return pull(since, seq);
      return store(push as Push[], seq);
    });
    // Outside the transaction: setting an alarm is asynchronous storage.
    if (moveAlarm) await host.setAlarm(at + LIMITS.idle);
    return res;
  }

  function pull(since: number, seq: number): Response {
    const found = rows<{ id: string; seq: number; gone: number; body: string }>(
      "SELECT id, seq, gone, body FROM records WHERE seq > ? ORDER BY seq LIMIT ?",
      since,
      LIMITS.page,
    );
    const records: LockedRecord[] = [];
    let bytes = 0;
    for (const r of found) {
      if (records.length > 0 && bytes + r.body.length > LIMITS.pageBytes) break;
      bytes += r.body.length;
      records.push({ id: r.id, seq: Number(r.seq), gone: Boolean(r.gone), body: r.body });
    }
    const more = records.length < found.length || found.length === LIMITS.page;
    return json(200, { records, seq, more });
  }

  function store(push: Push[], seq: number): Response {
    const totals = rows<{ n: number; size: number | null }>(
      "SELECT COUNT(*) AS n, SUM(LENGTH(body)) AS size FROM records",
    )[0] ?? { n: 0, size: 0 };
    let count = Number(totals.n);
    let size = Number(totals.size ?? 0);
    const accept: Push[] = [];
    const conflicts: string[] = [];
    for (const p of push) {
      const cur = rows<{ seq: number; len: number }>(
        "SELECT seq, LENGTH(body) AS len FROM records WHERE id = ?",
        p.id,
      )[0];
      // A write must say which version it replaces. If another device got there first, it is refused
      // and the device merges, so neither change is silently lost.
      if (Number(cur?.seq ?? 0) !== p.base) {
        conflicts.push(p.id);
        continue;
      }
      if (!cur) count++;
      size += p.body.length - Number(cur?.len ?? 0);
      accept.push(p);
    }
    if (count > LIMITS.records || Math.floor((size * 3) / 4) > LIMITS.total) {
      return json(413, { error: "full" });
    }
    const done: { id: string; seq: number }[] = [];
    let next = seq;
    for (const p of accept) {
      next++;
      sql.exec(
        "INSERT OR REPLACE INTO records (id, seq, gone, body) VALUES (?, ?, ?, ?)",
        p.id,
        next,
        p.gone ? 1 : 0,
        p.body,
      );
      done.push({ id: p.id, seq: next });
    }
    setMeta("seq", next);
    return json(200, { seq: next, done, conflicts });
  }

  return {
    async fetch(req) {
      try {
        return await handle(req);
      } catch {
        // Never the message: it could carry something someone sent.
        return json(500, { error: "server" });
      }
    },
    async alarm() {
      const at = now();
      // A tombstone goes once the window a replay could use has passed; an unused keep after a year.
      const touched = exists() ? Number(meta("touched") ?? 0) : 0;
      if (at - touched >= LIMITS.idle) {
        await host.deleteAll();
        return;
      }
      await host.setAlarm(touched + LIMITS.idle);
    },
  };
}
