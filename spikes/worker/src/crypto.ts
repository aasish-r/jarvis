// Field encryption at rest, exactly as spikes/contracts/crypto.md §2.
// AES-256-GCM, fresh 12-byte IV per write,
// AAD = utf8("jarvis-field-v1|" + table + "|" + rowId + "|" + column + "|" + keyId),
// stored as "f1." + keyId + "." + b64u(iv) + "." + b64u(ciphertext||tag).

export const CATEGORIES = ["tasks", "journal", "health", "finance", "memory"] as const;
export type Category = (typeof CATEGORIES)[number];

const enc = new TextEncoder();
const dec = new TextDecoder("utf-8", { fatal: true, ignoreBOM: false });

export function b64uEncode(bytes: Uint8Array): string {
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]!);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function b64uDecode(s: string): Uint8Array {
  if (!/^[A-Za-z0-9_-]*$/.test(s)) throw new CryptoError("bad-b64u");
  const pad = s.length % 4 === 0 ? "" : "=".repeat(4 - (s.length % 4));
  const bin = atob(s.replace(/-/g, "+").replace(/_/g, "/") + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export class CryptoError extends Error {
  constructor(public code: string) {
    super(code);
    this.name = "CryptoError";
  }
}

export function dekKeyId(category: Category, version = 1): string {
  return `dek:${category}:${version}`;
}

/** Import a granted DEK as a non-extractable AES-GCM key. The raw bytes are zeroed after import. */
export async function importDek(b64u: string): Promise<CryptoKey> {
  return importAesKey(b64uDecode(b64u));
}

/** Import 32 raw bytes as a non-extractable AES-256-GCM key, then zero the bytes. */
export async function importAesKey(raw: Uint8Array): Promise<CryptoKey> {
  try {
    if (raw.length !== 32) throw new CryptoError("bad-key-length");
    return await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
  } finally {
    raw.fill(0);
  }
}

// ---- v2 record keys (crypto.md §1, §2 v2) --------------------------------------------------------
/** Row ids that can sit inside a keyId: no "." (the f1./w1. separator) and no ":" (the keyId separator). */
export const ROW_ID = /^[A-Za-z0-9_-]{1,100}$/;

/** wrappedKeyId of a record key: `rk:<table>:<rowId>`. */
export function rkWrappedKeyId(table: string, rowId: string): string {
  return `rk:${table}:${rowId}`;
}

/** Field keyId under a record key: `rk:<table>:<rowId>:1`. */
export function rkKeyId(table: string, rowId: string, version = 1): string {
  return `rk:${table}:${rowId}:${version}`;
}

function fieldAad(table: string, rowId: string, column: string, keyId: string): Uint8Array {
  return enc.encode(`jarvis-field-v1|${table}|${rowId}|${column}|${keyId}`);
}

export async function encryptField(
  key: CryptoKey,
  keyId: string,
  table: string,
  rowId: string,
  column: string,
  plaintext: string,
  iv: Uint8Array = crypto.getRandomValues(new Uint8Array(12)),
): Promise<string> {
  if (keyId.includes(".")) throw new CryptoError("bad-key-id");
  const ct = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: fieldAad(table, rowId, column, keyId), tagLength: 128 },
    key,
    enc.encode(plaintext),
  );
  return `f1.${keyId}.${b64uEncode(iv)}.${b64uEncode(new Uint8Array(ct))}`;
}

export function parseStored(stored: string): { keyId: string; iv: Uint8Array; ct: Uint8Array } {
  const parts = stored.split(".");
  if (parts.length !== 4 || parts[0] !== "f1") throw new CryptoError("bad-envelope");
  const iv = b64uDecode(parts[2]!);
  if (iv.length !== 12) throw new CryptoError("bad-iv");
  return { keyId: parts[1]!, iv, ct: b64uDecode(parts[3]!) };
}

export async function decryptField(
  key: CryptoKey,
  expectedKeyId: string,
  table: string,
  rowId: string,
  column: string,
  stored: string,
): Promise<string> {
  const { keyId, iv, ct } = parseStored(stored);
  if (keyId !== expectedKeyId) throw new CryptoError("key-id-mismatch");
  try {
    const pt = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv, additionalData: fieldAad(table, rowId, column, keyId), tagLength: 128 },
      key,
      ct,
    );
    return dec.decode(pt);
  } catch {
    throw new CryptoError("decrypt-failed");
  }
}
