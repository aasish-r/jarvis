// One record, locked. Each gets its own random key, wrapped by the account key, so a key lent for one
// record later opens nothing else. The vault id, record id and write number are bound in as
// additional data: a body moved to another record, another keep or another write fails to open.
import type { Item } from "days";
import { b64u, concat, fromUtf8, random, unb64u, utf8 } from "./bytes.ts";
import type { Keys } from "./keys.ts";

const FORMAT = 1;
const HEAD = 1 + 4 + 12 + 48 + 12; // format, write number, wrap iv, wrapped key + tag, iv
const TAG = 16;
/** Plaintext is padded up to one of these sizes, so a body's length says little about what is in it. */
export const STEPS = [512, 2048, 8192, 15360];
/** The largest body the server accepts, in bytes. */
export const MAX_BODY = 16 * 1024;

/** What is inside a record. `t` is the edit time that decides which device's copy wins. */
export interface Plain {
  /** The item id, so a new device can put the record back on the right item. */
  i: string;
  t: number;
  item: Item | null;
}

export const tooBig = (e: unknown): boolean => e instanceof Error && e.message === "too-big";

const aad = (kind: "record" | "wrap", keys: Keys, rid: string, n: number) =>
  utf8(`jarvis-keep-v1|${kind}|${keys.vault}|${rid}|${n}`);

export function pad(data: Uint8Array): Uint8Array<ArrayBuffer> {
  const size = STEPS.find((s) => s >= data.length + 1);
  if (size === undefined) throw new Error("too-big");
  const out = new Uint8Array(size);
  out.set(data);
  out[data.length] = 0x80;
  return out;
}

export function unpad(data: Uint8Array): Uint8Array {
  let end = data.length - 1;
  while (end >= 0 && data[end] === 0) end--;
  if (end < 0 || data[end] !== 0x80) throw new Error("bad padding");
  return data.subarray(0, end);
}

export async function lock(keys: Keys, rid: string, n: number, plain: Plain): Promise<string> {
  const rk = random(32);
  try {
    const key = await crypto.subtle.importKey("raw", rk, "AES-GCM", false, ["encrypt"]);
    const iv = random(12);
    const ct = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv, additionalData: aad("record", keys, rid, n) },
      key,
      pad(utf8(JSON.stringify(plain))),
    );
    const wrapIv = random(12);
    const wrapped = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv: wrapIv, additionalData: aad("wrap", keys, rid, n) },
      keys.account,
      rk,
    );
    const head = new Uint8Array(5);
    head[0] = FORMAT;
    new DataView(head.buffer).setUint32(1, n);
    return b64u(concat(head, wrapIv, new Uint8Array(wrapped), iv, new Uint8Array(ct)));
  } finally {
    rk.fill(0);
  }
}

/** The write number a body claims. Readable without the key; it only counts. */
export function writeNumber(body: string): number {
  const bytes = unb64u(body);
  if (bytes.length < HEAD + TAG || bytes[0] !== FORMAT) throw new Error("bad record");
  return new DataView(bytes.buffer).getUint32(1);
}

/** Opens a body for record `rid`. Throws if anything about it was changed, moved or made with another code. */
export async function unlock(keys: Keys, rid: string, body: string): Promise<{ n: number; plain: Plain }> {
  const bytes = unb64u(body);
  if (bytes.length < HEAD + TAG || bytes[0] !== FORMAT) throw new Error("bad record");
  const n = new DataView(bytes.buffer).getUint32(1);
  const rk = new Uint8Array(
    await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: bytes.slice(5, 17), additionalData: aad("wrap", keys, rid, n) },
      keys.account,
      bytes.slice(17, 65),
    ),
  );
  try {
    const key = await crypto.subtle.importKey("raw", rk, "AES-GCM", false, ["decrypt"]);
    const clear = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: bytes.slice(65, 77), additionalData: aad("record", keys, rid, n) },
      key,
      bytes.slice(77),
    );
    const plain = JSON.parse(fromUtf8(unpad(new Uint8Array(clear)))) as Plain;
    if (typeof plain.i !== "string" || typeof plain.t !== "number") throw new Error("bad record");
    return { n, plain };
  } finally {
    rk.fill(0);
  }
}
