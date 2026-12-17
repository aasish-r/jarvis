// Words to items, end to end: on the device first, and Claude only when the person says send.
import { leaks } from "masking";
import { readHere } from "./here.ts";
import { hide } from "./hide.ts";
import type { ReadContext, ReadError, ReadRequest, ReadResult } from "./types.ts";
import { checkReply, MAX_TEXT, toReading } from "./wire.ts";

export interface ReadOptions {
  /** True once the person has seen the copy and chosen to send it. */
  send: boolean;
  /** The invite code from the link. */
  code?: string;
  fetch?: typeof fetch;
  /** Where the Worker answers. Defaults to `/api/read` on this site. */
  endpoint?: string;
  /** Words the person tapped to hide. */
  hidden?: readonly string[];
  /** Names or places the person tapped to show. */
  shown?: readonly string[];
}

const ERRORS: readonly ReadError[] = ["code", "limit", "blocked", "long", "unavailable", "unreadable"];
const byStatus = (status: number): ReadError =>
  status === 401 || status === 403
    ? "code"
    : status === 429
      ? "limit"
      : status === 413
        ? "long"
        : status === 422
          ? "blocked"
          : "unavailable";

/**
 * Read one sentence. The device reads it if it can, and nothing leaves. Otherwise, with `send`, the masked copy goes
 * to the Worker, and the answer is checked here again before it becomes items. Every result carries the segments.
 */
export async function read(text: string, ctx: ReadContext, opts: ReadOptions): Promise<ReadResult> {
  const h = hide(text, ctx.items, { hidden: opts.hidden ?? [], shown: opts.shown ?? [] });
  const segments = h.segments;
  const here = readHere(text, ctx);
  if (here) return { kind: "read", reading: here, segments };
  if (!opts.send) return { kind: "unsent", segments };
  const fail = (error: ReadError): ReadResult => ({ kind: "error", error, segments });

  if (new TextEncoder().encode(h.body.text).length > MAX_TEXT) return fail("long");
  if (!opts.code) return fail("code");
  // Fail closed: if anything private survived masking, it does not leave.
  if (leaks(h.body.text).length || h.body.wants.some((w) => leaks(w.title).length)) return fail("blocked");
  const request: ReadRequest = { code: opts.code, today: ctx.today, ...h.body };

  let res: Response;
  try {
    res = await (opts.fetch ?? fetch)(opts.endpoint ?? "/api/read", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(request),
    });
  } catch {
    return fail("unavailable");
  }
  let json: unknown;
  try {
    json = await res.json();
  } catch {
    return fail(res.ok ? "unreadable" : byStatus(res.status));
  }
  if (!res.ok) {
    const e = (json as { error?: unknown } | null)?.error;
    return fail(ERRORS.includes(e as ReadError) ? (e as ReadError) : byStatus(res.status));
  }
  const reply = checkReply(json, request);
  const reading = reply && toReading(reply, ctx, h.values, h.wantIds);
  return reading ? { kind: "read", reading, segments } : fail("unreadable");
}
