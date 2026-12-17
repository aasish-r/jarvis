// The server side of reading, apart from Cloudflare so it can be tested anywhere: check the invite code, the size,
// that nothing private is left, the daily limit; then ask Claude and check its answer strictly. Nothing here logs,
// and no error carries what someone wrote.
import type Anthropic from "@anthropic-ai/sdk";
import { type Day, iso, num } from "days";
import { leaks } from "masking";
import type { ReadError, ReadReply, ReadRequest } from "./types.ts";
import { checkReply, MAX_TEXT, MAX_WANTS, MODEL, REPLY_SCHEMA, SYSTEM, userTurn } from "./wire.ts";

export interface ReadServer {
  /** env.INVITE_CODES: comma separated. Empty: nobody may read. */
  codes: string | undefined;
  /** null when there is no API key. */
  claude: { messages: Pick<Anthropic["messages"], "create"> } | null;
  /** Count one read for this code today. False when today's reads are used up. */
  take: (code: string) => Promise<boolean>;
  /** The request came to localhost, where a short code such as "test" is allowed. Anywhere else it is refused. */
  local?: boolean;
  /** Wrong codes from one address, counted for a few minutes. Absent: not counted (tests, local runs). */
  guard?: Guard;
}

/** Slows down guessing: wrong codes counted per hashed address, forgotten within minutes. */
export interface Guard {
  /** True when this address has had too many wrong codes lately. */
  blocked(): Promise<boolean>;
  /** Count one wrong code from this address. */
  missed(): Promise<void>;
}

/** Invite codes shorter than this are refused unless the request is to localhost: they could be guessed. */
export const MIN_CODE = 16;

/** The body as text, or null as soon as it passes `cap` bytes, without reading the rest. A chunked body has no
 * length to trust, so the stream itself is counted. */
export async function readCapped(req: Request, cap: number): Promise<string | null> {
  if (Number(req.headers.get("content-length") ?? 0) > cap) return null;
  if (!req.body) return "";
  const reader = req.body.getReader();
  const parts: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > cap) {
      await reader.cancel().catch(() => {});
      return null;
    }
    parts.push(value);
  }
  const all = new Uint8Array(size);
  let at = 0;
  for (const p of parts) {
    all.set(p, at);
    at += p.length;
  }
  return new TextDecoder().decode(all);
}

export type ReadAnswer = { status: 200; body: ReadReply } | { status: number; body: { error: ReadError } };

const fail = (status: number, error: ReadError): ReadAnswer => ({ status, body: { error } });
/** The largest request body accepted, in bytes: the sentence plus want titles. */
export const MAX_BODY = 16 * 1024;

async function digest(s: string): Promise<Uint8Array> {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
}

/** The matching invite code, compared in constant time: every code is checked, by digest, with no early exit.
 * Codes shorter than `MIN_CODE` match only on localhost. */
export async function matchCode(given: string, codes: string | undefined, local = false): Promise<string | null> {
  const list = (codes ?? "")
    .split(",")
    .map((c) => c.trim())
    .filter((c) => c && (local || c.length >= MIN_CODE));
  const g = await digest(given);
  let found: string | null = null;
  for (const c of list) {
    const d = await digest(c);
    let diff = 0;
    for (let i = 0; i < d.length; i++) diff |= (d[i] ?? 0) ^ (g[i] ?? 0);
    if (diff === 0) found = c;
  }
  return found;
}

const isStr = (v: unknown, max: number): v is string => typeof v === "string" && v.length <= max;
const isDay = (v: unknown): v is Day => typeof v === "string" && /^\d{4}-\d\d-\d\d$/.test(v) && iso(num(v)) === v;

function parse(raw: string): ReadRequest | null {
  let v: unknown;
  try {
    v = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof v !== "object" || v === null || Array.isArray(v)) return null;
  const o = v as Record<string, unknown>;
  if (Object.keys(o).sort().join() !== "code,text,today,wants") return null;
  if (!isStr(o.code, 200) || !isDay(o.today) || typeof o.text !== "string" || !Array.isArray(o.wants)) return null;
  if (o.wants.length > MAX_WANTS) return null;
  const wants: ReadRequest["wants"] = [];
  for (const w of o.wants as unknown[]) {
    if (typeof w !== "object" || w === null) return null;
    const { id, title, ...rest } = w as Record<string, unknown>;
    if (Object.keys(rest).length || !isStr(id, 8) || !/^w\d{1,3}$/.test(id) || !isStr(title, 200)) return null;
    wants.push({ id, title });
  }
  return { code: o.code, today: o.today, text: o.text, wants };
}

/** Answer one POST /api/read body. */
export async function answerRead(raw: string, server: ReadServer): Promise<ReadAnswer> {
  if (new TextEncoder().encode(raw).length > MAX_BODY) return fail(413, "long");
  const req = parse(raw);
  if (!req) return fail(400, "unreadable");
  // Too many wrong codes from this address lately: wait, whatever this one is, so guessing gets nowhere.
  if (server.guard && (await server.guard.blocked())) return fail(429, "limit");
  const code = await matchCode(req.code, server.codes, server.local);
  if (!code) {
    await server.guard?.missed();
    return fail(403, "code");
  }
  if (!req.text.trim() || new TextEncoder().encode(req.text).length > MAX_TEXT) return fail(413, "long");
  // Refuse anything the device should have hidden: a contact, a code, a number or a money figure.
  if (leaks(req.text).length || req.wants.some((w) => leaks(w.title).length)) return fail(422, "blocked");
  if (!server.claude) return fail(503, "unavailable");
  if (!(await server.take(code))) return fail(429, "limit");

  const masked = { today: req.today, text: req.text, wants: req.wants };
  let msg: Anthropic.Message;
  try {
    msg = await server.claude.messages.create({
      model: MODEL,
      max_tokens: 4000,
      system: SYSTEM,
      output_config: { effort: "low", format: { type: "json_schema", schema: REPLY_SCHEMA } },
      messages: [{ role: "user", content: userTurn(masked) }],
    });
  } catch {
    return fail(503, "unavailable");
  }
  // A refusal or a cut-off answer is never read as items.
  if (msg.stop_reason === "refusal" || msg.stop_reason === "max_tokens") return fail(502, "unreadable");
  const text = msg.content.find((b) => b.type === "text")?.text;
  if (!text) return fail(502, "unreadable");
  let json: unknown;
  try {
    json = JSON.parse(text);
  } catch {
    return fail(502, "unreadable");
  }
  const reply = checkReply(json, masked);
  return reply ? { status: 200, body: reply } : fail(502, "unreadable");
}
