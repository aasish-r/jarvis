// POST /api/read: a masked sentence in, checked items out. The checks live in `reading/server` so they can be
// tested without Cloudflare. Nothing is logged here, not even on failure.
import Anthropic from "@anthropic-ai/sdk";
import { answerRead, MAX_BODY, readCapped } from "reading/server";
import { isLocal } from "vault/server";
import { type Env, json } from "./env.ts";
import { counter, guardFor } from "./limits.ts";

export async function read(req: Request, env: Env): Promise<Response> {
  if (req.method !== "POST") return json(405, { error: "unavailable" });
  // Counted as it arrives: a chunked body has no length to trust, and reading stops past the cap.
  const raw = await readCapped(req, MAX_BODY);
  if (raw === null) return json(413, { error: "long" });
  const max = Number(env.DAILY_READS) || 40;
  const answer = await answerRead(raw, {
    codes: env.INVITE_CODES,
    local: isLocal(req.url),
    guard: guardFor(req, env),
    claude: env.ANTHROPIC_API_KEY
      ? new Anthropic({ apiKey: env.ANTHROPIC_API_KEY, logLevel: "off", timeout: 30_000, maxRetries: 1 })
      : null,
    // The object is named by a digest of the code, so the code itself is not stored as a name.
    take: async (code) => (await counter(env, `read:${code}`)).take(new Date().toISOString().slice(0, 10), max),
  });
  return json(answer.status, answer.body);
}
