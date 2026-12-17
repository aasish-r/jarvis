import { type Env, json } from "./env.ts";
import { secure } from "./headers.ts";
import { read } from "./read.ts";
import { vault } from "./vault.ts";

export { Limits } from "./limits.ts";
export { Vault } from "./vault.ts";

async function route(req: Request, env: Env): Promise<Response> {
  const { pathname } = new URL(req.url);
  if (pathname === "/api/health") return json(200, { ok: true });
  // What the page needs to know before it can offer anything. No secrets.
  if (pathname === "/api/config") {
    return json(200, {
      google: env.GOOGLE_CLIENT_ID || null,
      claude: Boolean(env.ANTHROPIC_API_KEY && env.INVITE_CODES),
    });
  }
  if (pathname === "/api/read") return read(req, env);
  // A share meant for the service worker that reached us instead (it wasn't running). The body is never
  // read: whatever was shared stays unread, and the app opens as it is.
  if (pathname === "/share") return new Response(null, { status: 303, headers: { location: "/" } });
  if (pathname.startsWith("/api/vault")) return vault(req, env);
  if (pathname.startsWith("/api/")) return json(404, { error: "not-found" });
  return env.ASSETS.fetch(req);
}

export default {
  async fetch(req, env) {
    try {
      return secure(await route(req, env));
    } catch {
      // Never the message: it could carry what someone wrote.
      return secure(json(500, { error: "unavailable" }));
    }
  },
} satisfies ExportedHandler<Env>;
