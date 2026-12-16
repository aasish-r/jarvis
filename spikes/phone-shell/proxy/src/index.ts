// jarvis-spike-chat (T13, #623): the only server hop in an on-device conversation.
// The phone sends an already-masked Messages API request; this Worker checks it, adds the server-held
// Anthropic key and forwards it. It never stores or logs content. One content-free log entry per request:
// sizes, status, timing, and how many corpus canaries were found (must be 0; a hit is refused, not sent).
import { detect, mapStrings } from "pii";
import canaries from "../../../contracts/canaries.json";

export interface Env {
  ANTHROPIC_API_KEY?: string;
  SPIKE_TOKEN?: string;
  ANTHROPIC_URL: string;
  ALLOWED_MODELS: string;
}

export interface LogEntry {
  at: number;
  status: number;
  /** Error code when refused, else "forwarded". */
  outcome: string;
  requestBytes: number;
  responseBytes: number | null;
  canaryHits: number;
  detectorHits: number;
  upstreamMs: number | null;
  model: string | null;
}

export interface Deps {
  fetch: typeof fetch;
  log: (e: LogEntry) => void;
}

const MAX_BODY = 256 * 1024;
const MAX_TOKENS = 2048;

function strings(v: unknown): string[] {
  if (typeof v === "string") return [v];
  if (Array.isArray(v)) return v.flatMap(strings);
  if (v && typeof v === "object") return Object.values(v).flatMap(strings);
  return [];
}
const CANARIES = [...new Set([...strings(canaries.never_send), ...strings(canaries.pseudonymise)])].map((c) => c.toLowerCase());

/** Distinct corpus canaries in the raw body or any decoded JSON string (case-insensitive). */
export function canaryHits(raw: string, parsed: unknown): number {
  const hay = [raw, ...strings(parsed)].join("\n").toLowerCase();
  return CANARIES.filter((c) => hay.includes(c)).length;
}

/** Never-send detector hits (pii spike detectors) over decoded strings. */
export function detectorHits(parsed: unknown): number {
  const found = new Set<string>();
  mapStrings(parsed, (s) => {
    for (const d of detect(s)) found.add(`${d.type}:${d.canonical}`);
    return s;
  });
  return found.size;
}

const ring: LogEntry[] = [];
export const defaultDeps: Deps = {
  fetch: (...a) => fetch(...a),
  log: (e) => {
    ring.push(e);
    if (ring.length > 200) ring.shift();
    console.log(JSON.stringify({ t13: "chat", ...e }));
  },
};

function cors(req: Request): Record<string, string> {
  const origin = req.headers.get("origin") ?? "";
  // The Capacitor shell (https://localhost), local dev and Playwright (http://localhost|127.0.0.1:<port>).
  const ok = /^(https?:\/\/localhost(:\d+)?|http:\/\/127\.0\.0\.1(:\d+)?|capacitor:\/\/localhost)$/.test(origin);
  return ok
    ? {
        "access-control-allow-origin": origin,
        "access-control-allow-methods": "POST, OPTIONS",
        "access-control-allow-headers": "authorization, content-type, anthropic-version",
        "access-control-max-age": "600",
        vary: "origin",
      }
    : {};
}

function timingSafeEqual(a: string, b: string): boolean {
  const ea = new TextEncoder().encode(a);
  const eb = new TextEncoder().encode(b);
  if (ea.length !== eb.length) return false;
  return crypto.subtle.timingSafeEqual(ea, eb);
}

export async function handle(req: Request, env: Env, deps: Deps = defaultDeps): Promise<Response> {
  const url = new URL(req.url);
  const h = cors(req);
  const json = (status: number, body: unknown) =>
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...h } });

  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: h });
  if (url.pathname === "/health") return json(200, { ok: true, configured: Boolean(env.ANTHROPIC_API_KEY && env.SPIKE_TOKEN) });

  const authed = () => Boolean(env.SPIKE_TOKEN) && timingSafeEqual(req.headers.get("authorization") ?? "", `Bearer ${env.SPIKE_TOKEN}`);
  if (url.pathname === "/log" && req.method === "GET") {
    if (!authed()) return json(401, { error: "unauthorized" });
    return json(200, ring.slice(-100)); // content-free entries only
  }
  if (url.pathname !== "/v1/messages" || req.method !== "POST") return json(404, { error: "not-found" });

  const entry: LogEntry = {
    at: Date.now(), status: 0, outcome: "", requestBytes: 0, responseBytes: null,
    canaryHits: 0, detectorHits: 0, upstreamMs: null, model: null,
  };
  const refuse = (status: number, code: string) => {
    entry.status = status;
    entry.outcome = code;
    deps.log(entry);
    return json(status, { error: code });
  };

  if (!env.ANTHROPIC_API_KEY || !env.SPIKE_TOKEN) return refuse(503, "not-configured");
  if (!authed()) return refuse(401, "unauthorized");
  const raw = await req.text();
  entry.requestBytes = new TextEncoder().encode(raw).byteLength;
  if (entry.requestBytes > MAX_BODY) return refuse(413, "too-large");
  let body: Record<string, unknown>;
  try {
    body = JSON.parse(raw);
  } catch {
    return refuse(400, "bad-json");
  }
  entry.model = typeof body.model === "string" ? body.model.slice(0, 40) : null;
  entry.canaryHits = canaryHits(raw, body);
  entry.detectorHits = detectorHits(body);
  if (entry.canaryHits > 0 || entry.detectorHits > 0) return refuse(422, "pii-blocked");
  if (!env.ALLOWED_MODELS.split(",").includes(String(body.model))) return refuse(400, "model-not-allowed");
  if (typeof body.max_tokens !== "number" || body.max_tokens > MAX_TOKENS) return refuse(400, "bad-max-tokens");

  const t0 = Date.now();
  let up: Response;
  try {
    up = await deps.fetch(env.ANTHROPIC_URL, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "anthropic-version": req.headers.get("anthropic-version") ?? "2023-06-01",
        "x-api-key": env.ANTHROPIC_API_KEY,
      },
      body: raw,
    });
  } catch {
    entry.upstreamMs = Date.now() - t0;
    return refuse(502, "upstream-unreachable");
  }
  // Buffer (non-streaming spike) so the log can record the size; never inspect or log the content.
  const out = await up.arrayBuffer();
  entry.upstreamMs = Date.now() - t0;
  entry.status = up.status;
  entry.responseBytes = out.byteLength;
  entry.outcome = up.ok ? "forwarded" : "upstream-error";
  deps.log(entry);
  return new Response(out, { status: up.status, headers: { "content-type": up.headers.get("content-type") ?? "application/json", ...h } });
}

export default {
  fetch: (req: Request, env: Env) => handle(req, env),
} satisfies ExportedHandler<Env>;
