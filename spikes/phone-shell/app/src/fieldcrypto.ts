// Field encryption and key wrapping on the device, per contracts/crypto.md §1-§2 (v2 record keys).
// encryptField/decryptField/b64u follow spikes/worker/src/crypto.ts line for line; they are restated here
// because that file does not typecheck under the DOM lib (TS 5.9 BufferSource typing). test/vectors.test.ts
// pins both to contracts/vectors. What this module adds: w1. wrapping through WebCrypto wrapKey/unwrapKey,
// so a DEK or record key is unwrapped straight into a non-extractable CryptoKey and its raw bytes never
// exist in JS memory.

export class CryptoError extends Error {
  code: string;
  constructor(code: string) {
    super(code);
    this.code = code;
    this.name = "CryptoError";
  }
}

export function b64uEncode(bytes: Uint8Array): string {
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]!);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function b64uDecode(s: string): Uint8Array<ArrayBuffer> {
  if (!/^[A-Za-z0-9_-]*$/.test(s)) throw new CryptoError("bad-b64u");
  const pad = s.length % 4 === 0 ? "" : "=".repeat(4 - (s.length % 4));
  const bin = atob(s.replace(/-/g, "+").replace(/_/g, "/") + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

/** wrappedKeyId of a record key: `rk:<table>:<rowId>`. */
export const rkWrappedKeyId = (table: string, rowId: string) => `rk:${table}:${rowId}`;
/** Field keyId under a record key: `rk:<table>:<rowId>:1`. */
export const rkKeyId = (table: string, rowId: string, version = 1) => `rk:${table}:${rowId}:${version}`;

const dec = new TextDecoder("utf-8", { fatal: true, ignoreBOM: false });
const fieldAad = (table: string, rowId: string, column: string, keyId: string) =>
  new TextEncoder().encode(`jarvis-field-v1|${table}|${rowId}|${column}|${keyId}`);

export async function encryptField(
  key: CryptoKey,
  keyId: string,
  table: string,
  rowId: string,
  column: string,
  plaintext: string,
  iv: Uint8Array<ArrayBuffer> = crypto.getRandomValues(new Uint8Array(12)),
): Promise<string> {
  if (keyId.includes(".")) throw new CryptoError("bad-key-id");
  const ct = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: fieldAad(table, rowId, column, keyId), tagLength: 128 },
    key,
    new TextEncoder().encode(plaintext),
  );
  return `f1.${keyId}.${b64uEncode(iv)}.${b64uEncode(new Uint8Array(ct))}`;
}

export async function decryptField(
  key: CryptoKey,
  expectedKeyId: string,
  table: string,
  rowId: string,
  column: string,
  stored: string,
): Promise<string> {
  const parts = stored.split(".");
  if (parts.length !== 4 || parts[0] !== "f1") throw new CryptoError("bad-envelope");
  const iv = b64uDecode(parts[2]!);
  if (iv.length !== 12) throw new CryptoError("bad-iv");
  if (parts[1] !== expectedKeyId) throw new CryptoError("key-id-mismatch");
  try {
    const pt = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv, additionalData: fieldAad(table, rowId, column, parts[1]), tagLength: 128 },
      key,
      b64uDecode(parts[3]!),
    );
    return dec.decode(pt);
  } catch {
    throw new CryptoError("decrypt-failed");
  }
}

const enc = new TextEncoder();

/** AAD for a wrapped key: utf8("jarvis-wrap-v1|" + userId + "|" + wrappedKeyId + "|" + kekId). */
export function wrapAad(userId: string, wrappedKeyId: string, kekId: string): Uint8Array {
  return enc.encode(`jarvis-wrap-v1|${userId}|${wrappedKeyId}|${kekId}`);
}

/** Wrap an (extractable) AES key as "w1.<kekId>.<iv>.<ct||tag>". Used by the seed generator only. */
export async function wrapW1(
  kek: CryptoKey,
  kekId: string,
  userId: string,
  wrappedKeyId: string,
  key: CryptoKey,
  iv: Uint8Array<ArrayBuffer> = crypto.getRandomValues(new Uint8Array(12)),
): Promise<string> {
  const ct = await crypto.subtle.wrapKey("raw", key, kek, {
    name: "AES-GCM",
    iv: iv as BufferSource,
    additionalData: wrapAad(userId, wrappedKeyId, kekId) as BufferSource,
    tagLength: 128,
  });
  return `w1.${kekId}.${b64uEncode(iv)}.${b64uEncode(new Uint8Array(ct))}`;
}

/**
 * Unwrap a w1. string into a non-extractable AES-GCM key with the given usages.
 * The kek needs the "unwrapKey" usage; the unwrapped bytes stay inside WebCrypto.
 */
export async function unwrapW1(
  kek: CryptoKey,
  expectedKekId: string,
  userId: string,
  wrappedKeyId: string,
  stored: string,
  usages: KeyUsage[],
): Promise<CryptoKey> {
  const parts = stored.split(".");
  if (parts.length !== 4 || parts[0] !== "w1") throw new CryptoError("bad-wrap");
  if (parts[1] !== expectedKekId) throw new CryptoError("kek-id-mismatch");
  const iv = b64uDecode(parts[2]!);
  if (iv.length !== 12) throw new CryptoError("bad-iv");
  try {
    return await crypto.subtle.unwrapKey(
      "raw",
      b64uDecode(parts[3]!) as BufferSource,
      kek,
      { name: "AES-GCM", iv: iv as BufferSource, additionalData: wrapAad(userId, wrappedKeyId, expectedKekId) as BufferSource, tagLength: 128 },
      { name: "AES-GCM", length: 256 },
      false,
      usages,
    );
  } catch {
    throw new CryptoError("unwrap-failed");
  }
}

/** Import 32 raw bytes as a non-extractable key, then zero them. */
export async function importRaw(raw: Uint8Array, usages: KeyUsage[], extractable = false): Promise<CryptoKey> {
  try {
    if (raw.length !== 32) throw new CryptoError("bad-key-length");
    return await crypto.subtle.importKey("raw", raw as BufferSource, { name: "AES-GCM" }, extractable, usages);
  } finally {
    if (!extractable) raw.fill(0);
  }
}

// ---- key ids used by the spike dataset ------------------------------------------------------------
export const AMK_ID = "amk:amk:1";
export const DEK_ID = { finance: "dek:finance:1", tasks: "dek:tasks:1" } as const;
export type DekCategory = keyof typeof DEK_ID;
/** Which DEK wraps each table's record keys. */
export const TABLE_CATEGORY: Record<string, DekCategory> = {
  transactions: "finance",
  focus_sessions: "tasks",
  tasks: "tasks",
};

// ---- native → WebView key hand-off (Android Keystore plugin) --------------------------------------
// The native side holds the AMK under a Keystore key. To get it into the WebView without its bytes
// ever being a JS value, the page sends an ephemeral ECDH P-256 public key; native encrypts the AMK
// under HKDF(ECDH) and the page unwraps it with unwrapKey into a non-extractable CryptoKey.
export const HANDOFF_SALT = enc.encode("jarvis-handoff-v1");
export const handoffInfo = (pagePub: Uint8Array, nativePub: Uint8Array) =>
  enc.encode(`amk-handoff|${b64uEncode(pagePub)}|${b64uEncode(nativePub)}`);
export const handoffAad = (userId: string) => enc.encode(`jarvis-handoff-v1|${userId}|${AMK_ID}`);

export interface HandoffReply {
  /** Native ephemeral P-256 public key, raw uncompressed (65 bytes), b64u. */
  publicKey: string;
  iv: string;
  /** AES-GCM(AMK) ciphertext||tag, b64u. */
  ct: string;
}

export async function newHandoffKeyPair(): Promise<{ pair: CryptoKeyPair; publicRaw: Uint8Array }> {
  const pair = (await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, false, ["deriveBits"])) as CryptoKeyPair;
  const publicRaw = new Uint8Array(await crypto.subtle.exportKey("raw", pair.publicKey));
  return { pair, publicRaw };
}

/** Open the native reply into a non-extractable AMK (usages: wrapKey, unwrapKey; never encrypt/decrypt). */
export async function openHandoff(
  priv: CryptoKey,
  pagePub: Uint8Array,
  reply: HandoffReply,
  userId: string,
): Promise<CryptoKey> {
  const nativePubRaw = b64uDecode(reply.publicKey);
  const nativePub = await crypto.subtle.importKey("raw", nativePubRaw as BufferSource, { name: "ECDH", namedCurve: "P-256" }, true, []);
  const z = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: nativePub }, priv, 256));
  try {
    const ikm = await crypto.subtle.importKey("raw", z as BufferSource, "HKDF", false, ["deriveKey"]);
    const kek = await crypto.subtle.deriveKey(
      { name: "HKDF", hash: "SHA-256", salt: HANDOFF_SALT as BufferSource, info: handoffInfo(pagePub, nativePubRaw) as BufferSource },
      ikm,
      { name: "AES-GCM", length: 256 },
      false,
      ["unwrapKey"],
    );
    return await crypto.subtle.unwrapKey(
      "raw",
      b64uDecode(reply.ct) as BufferSource,
      kek,
      { name: "AES-GCM", iv: b64uDecode(reply.iv) as BufferSource, additionalData: handoffAad(userId) as BufferSource, tagLength: 128 },
      { name: "AES-GCM", length: 256 },
      false,
      ["wrapKey", "unwrapKey"],
    );
  } finally {
    z.fill(0);
  }
}
