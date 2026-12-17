// Keeps: one Durable Object with its own SQLite per vault id. The rules live in `vault/server`;
// this file only connects them to Cloudflare's storage. Nothing here logs.
import { DurableObject } from "cloudflare:workers";
import { createKeepServer, type KeepServer } from "vault/server";
import { type Env, json } from "./env.ts";
import { counter, guardFor } from "./limits.ts";

const VAULT_PATH = /^\/api\/vault\/([A-Za-z0-9_-]{22})(?:\/records)?$/;

export class Vault extends DurableObject<Env> {
  private server: KeepServer;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    const storage = ctx.storage;
    this.server = createKeepServer({
      sql: storage.sql,
      transaction: (fn) => storage.transactionSync(fn),
      invites: () => env.INVITE_CODES,
      setAlarm: (at) => storage.setAlarm(at),
      deleteAll: async () => {
        await storage.deleteAlarm();
        await storage.deleteAll();
      },
      guard: (req) => guardFor(req, env),
      admit: async (invite) => (await counter(env, `keeps:${invite}`)).admit(new Date().toISOString().slice(0, 10)),
    });
  }

  override fetch(req: Request): Promise<Response> {
    return this.server.fetch(req);
  }

  override async alarm(): Promise<void> {
    await this.server.alarm();
  }
}

export async function vault(req: Request, env: Env): Promise<Response> {
  const m = VAULT_PATH.exec(new URL(req.url).pathname);
  // Same answer as a keep that doesn't exist, so a malformed id says nothing either.
  if (!m) return json(404, { error: "unknown" });
  return env.VAULT.get(env.VAULT.idFromName(m[1] as string)).fetch(req);
}
