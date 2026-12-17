// Mail files (.eml, .mbox) to letters. Plain MIME reading: headers, multipart, base64 and quoted-printable,
// and the receiving server's own word on who signed the mail.
import type { Day } from "days";
import type { Letter } from "./types.ts";

export type Headers = [string, string][];

/** Bytes to text in the named charset; unknown charsets fall back to UTF-8 rather than failing. */
export function decodeBytes(bytes: Uint8Array, charset = "utf-8"): string {
  try {
    return new TextDecoder(charset.trim().toLowerCase() || "utf-8").decode(bytes);
  } catch {
    return new TextDecoder("utf-8").decode(bytes);
  }
}

export function base64Bytes(s: string): Uint8Array {
  const clean = s
    .replace(/[^A-Za-z0-9+/_-]/g, "")
    .replace(/-/g, "+")
    .replace(/_/g, "/");
  const padded = clean + "=".repeat((4 - (clean.length % 4)) % 4);
  try {
    const bin = atob(padded);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  } catch {
    return new Uint8Array();
  }
}

function qpBytes(s: string): Uint8Array {
  const t = s.replace(/=\r?\n/g, "");
  const out: number[] = [];
  for (let i = 0; i < t.length; i++) {
    const c = t[i] as string;
    if (c === "=" && /^[0-9A-Fa-f]{2}$/.test(t.slice(i + 1, i + 3))) {
      out.push(Number.parseInt(t.slice(i + 1, i + 3), 16));
      i += 2;
    } else out.push(c.charCodeAt(0) & 0xff);
  }
  return Uint8Array.from(out);
}

/** A string whose every char is one byte, back to bytes. */
const binBytes = (s: string) => Uint8Array.from(s, (c) => c.charCodeAt(0) & 0xff);

/** "=?UTF-8?B?...?=" and "=?utf-8?Q?...?=" words in a header. */
export function decodeWords(v: string): string {
  return v
    .replace(/(=\?[^?]+\?[bq]\?[^?]*\?=)\s+(?==\?)/gi, "$1")
    .replace(/=\?([^?]+)\?([bq])\?([^?]*)\?=/gi, (_m, cs: string, enc: string, data: string) => {
      const bytes = enc.toLowerCase() === "b" ? base64Bytes(data) : qpBytes(data.replace(/_/g, " "));
      return decodeBytes(bytes, cs.replace(/\*.*$/, ""));
    });
}

export function parseHeaders(block: string): Headers {
  const out: Headers = [];
  for (const line of block.split(/\r?\n/)) {
    if (/^[ \t]/.test(line) && out.length) {
      const last = out[out.length - 1] as [string, string];
      last[1] += ` ${line.trim()}`;
    } else {
      const m = /^([^:\s]+):\s*(.*)$/.exec(line);
      if (m) out.push([(m[1] ?? "").toLowerCase(), m[2] ?? ""]);
    }
  }
  return out;
}
export const header = (h: Headers, name: string) => h.find(([k]) => k === name.toLowerCase())?.[1];

function param(value: string, name: string): string | undefined {
  const m = new RegExp(`;\\s*${name}\\*?=\\s*(?:"([^"]*)"|([^;\\s]+))`, "i").exec(value);
  return (m?.[1] ?? m?.[2])?.replace(/^utf-8''/i, "");
}

/**
 * Who the receiving server says signed the mail: the first `Authentication-Results` (the one the person's own
 * provider added on top) with `dkim=pass`. Lower ones could have been written by anybody.
 */
export function signedBy(h: Headers): string | undefined {
  const first = h.find(([k]) => k === "authentication-results")?.[1];
  if (!first) return undefined;
  for (const m of first.matchAll(/dkim=pass\b[^;]*?header\.(?:d|i)=@?([a-z0-9.-]+)/gi)) {
    if (m[1]) return m[1].toLowerCase();
  }
  return undefined;
}

interface Part {
  plain?: string;
  html?: string;
}

function walkPart(raw: string, alreadyText: boolean, out: Part): void {
  const split = /\r?\n\r?\n/.exec(raw);
  const head = parseHeaders(split ? raw.slice(0, split.index) : raw);
  const body = split ? raw.slice(split.index + split[0].length) : "";
  const type = header(head, "content-type") ?? "text/plain";
  const mime = (type.split(";")[0] ?? "").trim().toLowerCase();
  if (mime.startsWith("multipart/")) {
    const boundary = param(type, "boundary");
    if (!boundary) return;
    const esc = boundary.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const parts = body.split(new RegExp(`^--${esc}(?:--)?[ \\t]*$`, "m")).slice(1, -1);
    for (const p of parts) walkPart(p.replace(/^\r?\n/, ""), alreadyText, out);
    return;
  }
  if (mime !== "text/plain" && mime !== "text/html") return;
  if (/^\s*attachment/i.test(header(head, "content-disposition") ?? "")) return;
  const enc = (header(head, "content-transfer-encoding") ?? "").trim().toLowerCase();
  const charset = param(type, "charset") ?? "utf-8";
  const text =
    enc === "base64"
      ? decodeBytes(base64Bytes(body), charset)
      : enc === "quoted-printable"
        ? decodeBytes(qpBytes(body), charset)
        : alreadyText
          ? body
          : decodeBytes(binBytes(body), charset);
  if (mime === "text/plain" && out.plain === undefined) out.plain = text;
  if (mime === "text/html" && out.html === undefined) out.html = text;
}

const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/** The day a `Date:` header names: in `timeZone` when given, else as the sender wrote it. */
export function dayOfHeader(value: string, timeZone?: string): Day | null {
  if (timeZone) {
    const t = Date.parse(value.replace(/\s*\([^)]*\)\s*$/, ""));
    if (!Number.isNaN(t)) return localDay(t, timeZone);
  }
  const m = /(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})/.exec(value);
  if (!m) return null;
  const mo = MONTHS.indexOf((m[2] ?? "").toLowerCase());
  if (mo < 0) return null;
  return `${m[3]}-${String(mo + 1).padStart(2, "0")}-${String(m[1]).padStart(2, "0")}`;
}

/** The calendar day of an instant in a time zone. */
export function localDay(ms: number, timeZone: string): Day {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(ms);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** A short stable id for mail with no Message-ID. */
function hash(s: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(36);
}

/** One .eml file to a letter. Bytes are best: then each part is read in its own charset. */
export function readEml(raw: string | Uint8Array, opts: { timeZone?: string } = {}): Letter | null {
  const alreadyText = typeof raw === "string";
  const s = typeof raw === "string" ? raw : Array.from(raw, (b) => String.fromCharCode(b)).join("");
  const split = /\r?\n\r?\n/.exec(s);
  if (!split) return null;
  const head = parseHeaders(s.slice(0, split.index));
  const from = header(head, "from");
  const date = header(head, "date");
  if (!from || !date) return null;
  const on = dayOfHeader(date, opts.timeZone);
  if (!on) return null;
  const parts: Part = {};
  walkPart(s, alreadyText, parts);
  // Raw bytes in a header are UTF-8 in practice; encoded words cover the rest.
  const text = (v: string) => decodeWords(alreadyText ? v : decodeBytes(binBytes(v)));
  const subject = text(header(head, "subject") ?? "");
  const id = (header(head, "message-id") ?? "").replace(/[<>\s]/g, "") || `eml-${hash(`${from}|${date}|${subject}`)}`;
  const signer = signedBy(head);
  return {
    id,
    from: text(from),
    subject,
    on,
    text: parts.plain ?? "",
    ...(parts.html !== undefined ? { html: parts.html } : {}),
    ...(signer ? { signedBy: signer } : {}),
  };
}

/** An .mbox file (one or many mails, as Google Takeout writes them) to letters. */
export function readMbox(raw: string, opts: { timeZone?: string } = {}): Letter[] {
  const chunks = raw.split(/^From [^\n]*\r?\n/m).filter((c) => c.trim());
  const out: Letter[] = [];
  for (const c of chunks) {
    const letter = readEml(c.replace(/^>(>*From )/gm, "$1"), opts);
    if (letter) out.push(letter);
  }
  return out;
}
