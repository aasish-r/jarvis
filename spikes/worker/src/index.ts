// Spike Worker entry: shared-token auth, then forwards /v1/spike/u/:userId/<route> to that user's
// UserVault (idFromName(userId)). Never logs requests or bodies; observability is off in wrangler.jsonc.
import type { Env } from "./vault";
export { UserVault } from "./vault";

const PREFIX = /^\/v1\/spike\/u\/([A-Za-z0-9_-]{1,64})(\/.*)$/;
const enc = new TextEncoder();

function err(code: string, status: number): Response {
  return new Response(JSON.stringify({ error: code }), { status, headers: { "content-type": "application/json" } });
}

async function tokenOk(header: string | null, secret: string | undefined): Promise<boolean> {
  if (!secret || !header?.startsWith("Bearer ")) return false;
  // Compare digests so the comparison time does not depend on where the strings differ.
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(header.slice(7))),
    crypto.subtle.digest("SHA-256", enc.encode(secret)),
  ]);
  return crypto.subtle.timingSafeEqual(a, b);
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const url = new URL(req.url);
    const m = PREFIX.exec(url.pathname);
    if (!m) return err("not-found", 404);
    if (!(await tokenOk(req.headers.get("authorization"), env.SPIKE_TOKEN))) return err("unauthorized", 401);
    if (url.search) return err("no-query-allowed", 400); // keys travel only in JSON bodies
    const [, userId, route] = m;
    const stub = env.USER_VAULT.get(env.USER_VAULT.idFromName(userId!));
    return stub.fetch(
      new Request(`https://vault${route}`, {
        method: req.method,
        headers: { "content-type": "application/json" },
        body: req.method === "POST" ? req.body : undefined,
      }),
    );
  },
} satisfies ExportedHandler<Env>;
