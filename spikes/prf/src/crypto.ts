// PRF → KEK → AMK wrap/unwrap, exactly as spikes/contracts/crypto.md §1.
// Runs unchanged in the browser and in Node 24 (both have Web Crypto).

const enc = new TextEncoder();
const subtle = globalThis.crypto.subtle;

export const AMK_KEY_ID = "amk:amk:1"; // keyId of the wrapped key: <kind>:<"amk">:<version>
export const PRF_KEK_ID = "prf:amk:1"; // kekId of the passkey-derived KEK that wraps the AMK
export const FINGERPRINT_MESSAGE = "jarvis-prf-spike-fingerprint-v1";

type Bytes = Uint8Array<ArrayBuffer>;

export function b64u(bytes: ArrayBuffer | ArrayBufferView): string {
  const u8 =
    bytes instanceof ArrayBuffer
      ? new Uint8Array(bytes)
      : new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let s = "";
  for (const b of u8) s += String.fromCharCode(b);
  return btoa(s).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

export function fromB64u(s: string): Bytes {
  if (!/^[A-Za-z0-9_-]*$/.test(s)) throw new Error("bad_b64u");
  const pad = s.length % 4 === 2 ? "==" : s.length % 4 === 3 ? "=" : "";
  if (s.length % 4 === 1) throw new Error("bad_b64u");
  const bin = atob(s.replaceAll("-", "+").replaceAll("_", "/") + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function hex(bytes: ArrayBuffer | Uint8Array): string {
  return Array.from(bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

/** PRF eval input `first`: SHA-256(utf8("jarvis-prf-v1")). Fixed per app. */
export async function prfSalt(): Promise<Bytes> {
  return new Uint8Array(await subtle.digest("SHA-256", enc.encode("jarvis-prf-v1")));
}

async function hkdfParams(credentialId: Uint8Array) {
  return {
    name: "HKDF",
    hash: "SHA-256",
    salt: enc.encode("jarvis-prf-kek"),
    info: enc.encode("amk-wrap|" + b64u(credentialId)),
  } as const;
}

/** KEK = HKDF-SHA-256(IKM = PRF output, salt = "jarvis-prf-kek", info = "amk-wrap|" + b64u(credId)). Non-extractable. */
export async function deriveKek(prfOutput: BufferSource, credentialId: Uint8Array): Promise<CryptoKey> {
  const ikm = await subtle.importKey("raw", prfOutput, "HKDF", false, ["deriveKey"]);
  return subtle.deriveKey(await hkdfParams(credentialId), ikm, { name: "AES-GCM", length: 256 }, false, [
    "wrapKey",
    "unwrapKey",
    "encrypt",
    "decrypt",
  ]);
}

/** The same KEK as raw bytes. Used only by tests to cross-check against crypto.md. */
export async function deriveKekBytes(prfOutput: BufferSource, credentialId: Uint8Array): Promise<Bytes> {
  const ikm = await subtle.importKey("raw", prfOutput, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await subtle.deriveBits(await hkdfParams(credentialId), ikm, 256));
}

export interface WrapContext {
  userId: string;
  wrappedKeyId: string;
  kekId: string;
}

export function wrapAad(ctx: WrapContext): Bytes {
  return enc.encode("jarvis-wrap-v1|" + ctx.userId + "|" + ctx.wrappedKeyId + "|" + ctx.kekId);
}

export function formatWrapped(kekId: string, iv: Uint8Array, ctAndTag: ArrayBuffer | Uint8Array): string {
  return "w1." + kekId + "." + b64u(iv) + "." + b64u(ctAndTag);
}

export function parseWrapped(stored: string): { kekId: string; iv: Bytes; ct: Bytes } {
  const parts = stored.split(".");
  if (parts.length !== 4 || parts[0] !== "w1") throw new Error("bad_wrapped_format");
  const iv = fromB64u(parts[2]);
  const ct = fromB64u(parts[3]);
  if (iv.length !== 12 || ct.length < 16) throw new Error("bad_wrapped_format");
  return { kekId: parts[1], iv, ct };
}

/** Wrap raw key bytes (contract `wrap.json` shape). `iv` is only passed by deterministic vectors. */
export async function wrapRaw(kek: CryptoKey, key: Uint8Array, ctx: WrapContext, iv?: Uint8Array): Promise<string> {
  const nonce = iv ?? crypto.getRandomValues(new Uint8Array(12));
  const ct = await subtle.encrypt(
    { name: "AES-GCM", iv: nonce as Bytes, additionalData: wrapAad(ctx), tagLength: 128 },
    kek,
    key as Bytes,
  );
  return formatWrapped(ctx.kekId, nonce, ct);
}

/** Wrap a CryptoKey (format raw) without its bytes passing through app code. */
export async function wrapCryptoKey(kek: CryptoKey, key: CryptoKey, ctx: WrapContext): Promise<string> {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await subtle.wrapKey("raw", key, kek, {
    name: "AES-GCM",
    iv,
    additionalData: wrapAad(ctx),
    tagLength: 128,
  });
  return formatWrapped(ctx.kekId, iv, ct);
}

export async function unwrapRaw(kek: CryptoKey, stored: string, ctx: WrapContext): Promise<Bytes> {
  const w = parseWrapped(stored);
  if (w.kekId !== ctx.kekId) throw new Error("kek_id_mismatch");
  return new Uint8Array(
    await subtle.decrypt({ name: "AES-GCM", iv: w.iv, additionalData: wrapAad(ctx), tagLength: 128 }, kek, w.ct),
  );
}

export interface AmkKeys {
  /** AES-GCM key for wrapping DEKs. Non-extractable. */
  aes: CryptoKey;
  /** HMAC-SHA-256 view of the same 32 bytes, for the fingerprint. Non-extractable. */
  hmac: CryptoKey;
}

/** Unwrap the AMK straight into non-extractable CryptoKeys: its bytes never reach JS. */
export async function unwrapAmk(kek: CryptoKey, stored: string, ctx: WrapContext): Promise<AmkKeys> {
  const w = parseWrapped(stored);
  if (w.kekId !== ctx.kekId) throw new Error("kek_id_mismatch");
  const params = { name: "AES-GCM", iv: w.iv, additionalData: wrapAad(ctx), tagLength: 128 };
  const aes = await subtle.unwrapKey("raw", w.ct, kek, params, { name: "AES-GCM", length: 256 }, false, [
    "wrapKey",
    "unwrapKey",
    "encrypt",
    "decrypt",
  ]);
  const hmac = await subtle.unwrapKey("raw", w.ct, kek, params, { name: "HMAC", hash: "SHA-256", length: 256 }, false, [
    "sign",
  ]);
  return { aes, hmac };
}

/** A fresh AMK as an extractable AES key, only so it can be wrapped once on the first device. */
export async function generateAmkForWrapping(): Promise<CryptoKey> {
  return subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt"]);
}

/** First 8 bytes of SHA-256(HMAC-SHA-256(AMK, fixed message)), hex. Never the key itself. */
export async function amkFingerprint(hmacKey: CryptoKey): Promise<string> {
  const mac = await subtle.sign("HMAC", hmacKey, enc.encode(FINGERPRINT_MESSAGE));
  return hex(new Uint8Array(await subtle.digest("SHA-256", mac)).slice(0, 8));
}

/** The same fingerprint from raw AMK bytes (tests only). */
export async function amkFingerprintFromBytes(amk: Uint8Array): Promise<string> {
  const k = await subtle.importKey("raw", amk as Bytes, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return amkFingerprint(k);
}

/** First 8 bytes of SHA-256(PRF output), hex. */
export async function prfFingerprint(prfOutput: BufferSource): Promise<string> {
  return hex(new Uint8Array(await subtle.digest("SHA-256", prfOutput)).slice(0, 8));
}
