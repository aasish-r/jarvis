// POST /api/read: a masked sentence in, checked items out. The checks live in `reading/server` so they can be
// tested without Cloudflare. Nothing is logged here, not even on failure.
import Anthropic from "@anthropic-ai/sdk";
import { answerRead, MAX_BODY } from "reading/server";
import { type Env, json } from "./env.ts";
import type { Limits } from "./limits.ts";

async function hex(s: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function read(req: Request, env: Env): Promise<Response> {
  if (req.method !== "POST") return json(405, { error: "unavailable" });
  const length = Number(req.headers.get("content-length") ?? 0);
  if (length > MAX_BODY) return json(413, { error: "long" });
  const raw = await req.text();
  const limits = env.LIMITS as DurableObjectNamespace<Limits>;
  const max = Number(env.DAILY_READS) || 40;
  const answer = await answerRead(raw, {
    codes: env.INVITE_CODES,
    claude: env.ANTHROPIC_API_KEY
      ? new Anthropic({ apiKey: env.ANTHROPIC_API_KEY, logLevel: "off", timeout: 30_000, maxRetries: 1 })
      : null,
    // The object is named by a digest of the code, so the code itself is not stored as a name.
    take: async (code) =>
      limits.get(limits.idFromName(await hex(code))).take(new Date().toISOString().slice(0, 10), max),
  });
  return json(answer.status, answer.body);
}
