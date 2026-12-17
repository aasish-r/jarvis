// Mail read straight from Google into this tab. It asks only for mail that could hold a bank alert, a bill or
// a booking, about the last hundred days. Bodies stay in memory long enough to be read into facts.
import type { Day } from "days";
import { iso, num } from "days";
import { base64Bytes, decodeBytes, type Headers, header, type Letter, localDay, signedBy } from "mail";
import { forget, googleError } from "./auth.ts";

const API = "https://gmail.googleapis.com/gmail/v1/users/me";

/** Words Gmail's `from:` matches in an address or a name. Brands, not people. */
export const SENDERS = [
  // banks and cards
  "hdfcbank",
  "icicibank",
  "axisbank",
  "sbi",
  "sbicard",
  "kotak",
  "idfcfirstbank",
  "yesbank",
  "indusind",
  "rblbank",
  "aubank",
  "federalbank",
  "hsbc",
  "sc.com",
  "bankofbaroda",
  "pnb",
  "canarabank",
  "unionbank",
  "bank.in",
  "americanexpress",
  "onecard",
  "bobcard",
  // travel, stays, tickets
  "goindigo",
  "airindia",
  "akasaair",
  "spicejet",
  "irctc",
  "makemytrip",
  "goibibo",
  "cleartrip",
  "easemytrip",
  "ixigo",
  "booking.com",
  "agoda",
  "airbnb",
  "oyo",
  "redbus",
  "abhibus",
  "bookmyshow",
  "insider.in",
  // bills, loans, insurance, investments
  "netflix",
  "spotify",
  "airtel",
  "jio",
  "bescom",
  "tatapower",
  "bajajfinserv",
  "tatacapital",
  "licindia",
  "starhealth",
  "hdfclife",
  "icicilombard",
  "acko",
  "groww",
  "zerodha",
  "kuvera",
  "camsonline",
  "kfintech",
];

/** Words that mark money or a booking, wherever the mail came from. */
export const WORDS = [
  "debited",
  "credited",
  '"transaction alert"',
  '"available balance"',
  '"amount due"',
  '"payment due"',
  "EMI",
  "SIP",
  "premium",
  "renewal",
  '"booking confirmed"',
  '"e-ticket"',
  "PNR",
  "itinerary",
  '"reservation confirmed"',
  '"check-in"',
  "cancelled",
];

/** The narrow search. Promotions are left out: a bank's offers never say what was spent. */
export function query(since: Day): string {
  const [y, m, d] = since.split("-");
  return `after:${y}/${m}/${d} -category:promotions -category:social (from:(${SENDERS.join(" OR ")}) OR ${WORDS.join(" OR ")})`;
}

interface Part {
  mimeType?: string;
  filename?: string;
  headers?: { name: string; value: string }[];
  body?: { data?: string; size?: number };
  parts?: Part[];
}
export interface GmailMessage {
  id: string;
  internalDate?: string;
  payload?: Part;
}

const headersOf = (p: Part | undefined): Headers =>
  (p?.headers ?? []).map((h) => [h.name.toLowerCase(), h.value] as [string, string]);

/** Largest body kept for reading. A statement-sized HTML mail is cut, never the start of it. */
const MAX_BODY = 400_000;

function bodies(p: Part | undefined, out: { text?: string; html?: string }): void {
  if (!p) return;
  if (p.parts?.length) {
    for (const c of p.parts) bodies(c, out);
    return;
  }
  const mime = (p.mimeType ?? "").toLowerCase();
  if (p.filename || !p.body?.data || (mime !== "text/plain" && mime !== "text/html")) return;
  const charset = /charset="?([^";\s]+)/i.exec(header(headersOf(p), "content-type") ?? "")?.[1];
  const text = decodeBytes(base64Bytes(p.body.data), charset).slice(0, MAX_BODY);
  if (mime === "text/plain") out.text ??= text;
  else out.html ??= text;
}

/** One Gmail API message to a letter. */
export function toLetter(m: GmailMessage, timeZone?: string): Letter | null {
  const h = headersOf(m.payload);
  const ms = Number(m.internalDate);
  if (!m.payload || !Number.isFinite(ms)) return null;
  const zone = timeZone ?? Intl.DateTimeFormat().resolvedOptions().timeZone;
  const b: { text?: string; html?: string } = {};
  bodies(m.payload, b);
  const signer = signedBy(h);
  return {
    id: m.id,
    from: header(h, "from") ?? "",
    subject: header(h, "subject") ?? "",
    on: localDay(ms, zone),
    text: b.text ?? "",
    ...(b.html !== undefined ? { html: b.html } : {}),
    ...(signer ? { signedBy: signer } : {}),
  };
}

export interface ReadOptions {
  /** The first day to ask for. Defaults to a hundred days before today. */
  since?: Day;
  today?: Day;
  /** Called as mail is read: "214 of 340". */
  onProgress?: (p: { read: number; total: number }) => void;
  fetch?: typeof fetch;
  /** Most mails to read; the newest come first. */
  max?: number;
  /** How many requests at once. Gmail allows more; a phone on a weak network does not. */
  at?: number;
  timeZone?: string;
  /** Waiting between retries; replaced in tests. */
  wait?: (ms: number) => Promise<void>;
  signal?: AbortSignal;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** A GET to Google with the key, retrying when Google says slow down or fails for a moment. */
export async function get<T>(
  url: string,
  token: string,
  o: Pick<ReadOptions, "fetch" | "wait" | "signal">,
): Promise<T> {
  const f = o.fetch ?? fetch;
  const wait = o.wait ?? sleep;
  for (let attempt = 0; ; attempt++) {
    const res = await f(url, {
      headers: { authorization: `Bearer ${token}` },
      // No cookies, no referrer: Google learns only what the key already tells it.
      credentials: "omit",
      referrerPolicy: "no-referrer",
      ...(o.signal ? { signal: o.signal } : {}),
    });
    if (res.ok) return (await res.json()) as T;
    if (res.status === 401) {
      forget();
      throw googleError("expired", "The Google key has expired. Connect again to keep reading.");
    }
    const body = res.status === 403 ? await res.text().catch(() => "") : "";
    const slowDown = res.status === 429 || res.status >= 500 || /rateLimitExceeded|userRateLimitExceeded/.test(body);
    if (res.status === 403 && !slowDown) throw googleError("denied", "Google refused this read. Was access unticked?");
    if (!slowDown || attempt >= 5) throw googleError("failed", `Google kept failing (${res.status}). Try again later.`);
    const after = Number(res.headers.get("retry-after"));
    await wait(Number.isFinite(after) && after > 0 ? after * 1000 : 500 * 2 ** attempt + Math.random() * 250);
  }
}

/** Read the matching mail as letters, newest first. Nothing leaves this tab except the requests to Gmail. */
export async function fetchLetters(token: string, o: ReadOptions = {}): Promise<Letter[]> {
  const today = o.today ?? localDay(Date.now(), o.timeZone ?? Intl.DateTimeFormat().resolvedOptions().timeZone);
  const since = o.since ?? iso(num(today) - 100);
  const max = o.max ?? 1500;
  const q = encodeURIComponent(query(since));
  const ids: string[] = [];
  let page: string | undefined;
  do {
    const url = `${API}/messages?q=${q}&maxResults=500${page ? `&pageToken=${encodeURIComponent(page)}` : ""}`;
    const r = await get<{ messages?: { id: string }[]; nextPageToken?: string }>(url, token, o);
    for (const m of r.messages ?? []) if (ids.length < max) ids.push(m.id);
    page = ids.length < max ? r.nextPageToken : undefined;
  } while (page);

  const out: (Letter | null)[] = new Array(ids.length).fill(null);
  let next = 0;
  let read = 0;
  o.onProgress?.({ read, total: ids.length });
  const worker = async () => {
    while (next < ids.length) {
      const k = next++;
      const id = ids[k] as string;
      const m = await get<GmailMessage>(
        `${API}/messages/${encodeURIComponent(id)}?format=full&fields=id,internalDate,payload`,
        token,
        o,
      );
      out[k] = toLetter(m, o.timeZone);
      read++;
      o.onProgress?.({ read, total: ids.length });
    }
  };
  await Promise.all(Array.from({ length: Math.min(o.at ?? 6, ids.length) }, worker));
  return out.filter((l): l is Letter => l !== null);
}
