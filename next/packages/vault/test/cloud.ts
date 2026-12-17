// A stand-in for Cloudflare in tests: one node:sqlite database per vault id, like one Durable Object
// per `idFromName`, with the same server code the Worker runs.
import { DatabaseSync } from "node:sqlite";
import { addMiss, admitKeep, type CountStore, memoryCounts, tooManyMisses } from "../src/limits.ts";
import { createKeepServer, type KeepHost, type KeepServer } from "../src/server.ts";

/** An invented invite, long enough for a server that isn't on localhost. */
export const INVITE = "meera-invite-7k3m-qx9p"; // pragma: allowlist secret

export interface FakeVault {
  db: () => DatabaseSync;
  server: KeepServer;
  alarm: number | null;
}

export interface Sent {
  method: string;
  url: string;
  headers: Record<string, string>;
  body: string;
}

export function cloud(invites: string | undefined = INVITE) {
  const vaults = new Map<string, FakeVault>();
  const clock = { now: Date.now() };
  const sent: Sent[] = [];
  // What the Worker's `Limits` objects hold: one per invite for keeps made, one per address for wrong invites.
  const counts = new Map<string, CountStore & { size(): number }>();
  const countsFor = (name: string) => {
    const had = counts.get(name);
    if (had) return had;
    const made = memoryCounts();
    counts.set(name, made);
    return made;
  };

  function vaultFor(id: string): FakeVault {
    const had = vaults.get(id);
    if (had) return had;
    let db = new DatabaseSync(":memory:");
    const v: FakeVault = { db: () => db, server: undefined as unknown as KeepServer, alarm: null };
    const host: KeepHost = {
      sql: {
        // Like Durable Object SQL: runs at once, rows on request.
        exec(q, ...b) {
          const rows = db.prepare(q).all(...b);
          return { toArray: () => rows };
        },
      },
      transaction(fn) {
        db.exec("BEGIN");
        try {
          const r = fn();
          db.exec("COMMIT");
          return r;
        } catch (e) {
          db.exec("ROLLBACK");
          throw e;
        }
      },
      invites: () => invites,
      setAlarm: (at) => {
        v.alarm = at;
      },
      deleteAll: async () => {
        db.close();
        db = new DatabaseSync(":memory:");
        v.alarm = null;
      },
      now: () => clock.now,
      guard: (req) => {
        const store = countsFor(`addr:${req.headers.get("cf-connecting-ip") ?? ""}`);
        return {
          blocked: () => tooManyMisses(store, clock.now),
          missed: async () => void (await addMiss(store, clock.now)),
        };
      },
      admit: (invite) => admitKeep(countsFor(`keeps:${invite}`), new Date(clock.now).toISOString().slice(0, 10)),
    };
    v.server = createKeepServer(host);
    vaults.set(id, v);
    return v;
  }

  /** What the Worker does: pick the vault's object by the id in the path and hand the request over. */
  async function fetchFn(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
    const req = new Request(input, init);
    // Logs plain bodies only, so a streamed one reaches the server unread.
    const raw = init?.body;
    const body = typeof raw === "string" ? raw : raw instanceof Uint8Array ? new TextDecoder().decode(raw) : "";
    sent.push({ method: req.method, url: req.url, headers: Object.fromEntries(req.headers), body });
    const id = /^\/api\/vault\/([A-Za-z0-9_-]{22})(?:\/records)?$/.exec(new URL(req.url).pathname)?.[1];
    if (!id) return new Response(JSON.stringify({ error: "unknown" }), { status: 404 });
    return vaultFor(id).server.fetch(req);
  }

  /** Every value in every table of every vault, as one string, for looking for leaks. */
  function dump(): string {
    const out: string[] = [];
    for (const v of vaults.values()) {
      const tables = v.db().prepare("SELECT name FROM sqlite_master WHERE type = 'table'").all() as { name: string }[];
      for (const { name } of tables) out.push(JSON.stringify(v.db().prepare(`SELECT * FROM ${name}`).all()));
    }
    return out.join("\n");
  }

  return { vaults, vaultFor, fetch: fetchFn as typeof fetch, clock, sent, dump, counts };
}
