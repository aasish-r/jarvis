// Everything the device needs comes from the code, by HKDF with a separate label for each use.
// The server gets only the vault id and a public key, so a copy of its tables cannot sign a request.
import { b64u, concat, random, sha256, unb64u, utf8 } from "./bytes.ts";
import { codeBytes } from "./code.ts";
import type { KeepCode } from "./types.ts";

const SALT = utf8("jarvis-keep-v1");
// Ed25519 private keys travel in PKCS#8; this is the fixed prefix before the 32-byte seed (RFC 8410).
const PKCS8_PREFIX = Uint8Array.from([
  0x30, 0x2e, 0x02, 0x01, 0x00, 0x30, 0x05, 0x06, 0x03, 0x2b, 0x65, 0x70, 0x04, 0x22, 0x04, 0x20,
]);
/** How far a request's clock may be from the server's. Nonces are remembered for twice this. */
export const WINDOW_MS = 5 * 60_000;
export const VAULT_ID = /^[A-Za-z0-9_-]{22}$/;

export interface Keys {
  /** Where the records live. Derived from the public key, so the server can check the two belong together. */
  vault: string;
  /** Raw Ed25519 public key, b64u. The only thing the server stores about the person. */
  publicKey: string;
  /** Signs requests. Cannot be exported. */
  sign: CryptoKey;
  /** Wraps each record's own key. AES-GCM, cannot be exported. */
  account: CryptoKey;
  /** Turns an item id into a record id the server cannot link back. HMAC, cannot be exported. */
  index: CryptoKey;
}

async function hkdf(base: CryptoKey, label: string, bits: number): Promise<Uint8Array<ArrayBuffer>> {
  return new Uint8Array(
    await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt: SALT, info: utf8(label) }, base, bits),
  );
}

export async function vaultIdFor(publicKey: Uint8Array<ArrayBuffer>): Promise<string> {
  return b64u((await sha256(concat(utf8("jarvis-keep-v1|vault|"), publicKey))).slice(0, 16));
}

export async function deriveKeys(code: KeepCode): Promise<Keys> {
  const base = await crypto.subtle.importKey("raw", codeBytes(code), "HKDF", false, ["deriveBits", "deriveKey"]);
  const seed = await hkdf(base, "proof", 256);
  const pkcs8 = concat(PKCS8_PREFIX, seed);
  // Imported once as extractable only to read its public half; the key kept is not extractable.
  const open = await crypto.subtle.importKey("pkcs8", pkcs8, { name: "Ed25519" }, true, ["sign"]);
  const jwk = (await crypto.subtle.exportKey("jwk", open)) as JsonWebKey;
  if (!jwk.x) throw new Error("no public key");
  const sign = await crypto.subtle.importKey("pkcs8", pkcs8, { name: "Ed25519" }, false, ["sign"]);
  seed.fill(0);
  pkcs8.fill(0);
  const pub = unb64u(jwk.x);
  const account = await crypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: SALT, info: utf8("account") },
    base,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
  const index = await crypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: SALT, info: utf8("record-id") },
    base,
    { name: "HMAC", hash: "SHA-256", length: 256 },
    false,
    ["sign"],
  );
  return { vault: await vaultIdFor(pub), publicKey: b64u(pub), sign, account, index };
}

/** The record id for an item: the same on every device, meaningless to the server. */
export async function recordId(keys: Keys, itemId: string): Promise<string> {
  const mac = new Uint8Array(await crypto.subtle.sign("HMAC", keys.index, utf8(`item|${itemId}`)));
  return b64u(mac.slice(0, 16));
}

/** What a request signs: the method, the path with its query, the time, a one-off nonce and the body's hash. */
async function message(method: string, path: string, ts: number, nonce: string, body: Uint8Array<ArrayBuffer>) {
  const hash = b64u(await sha256(body));
  return utf8(`jarvis-keep-v1 request\n${method.toUpperCase()}\n${path}\n${ts}\n${nonce}\n${hash}`);
}

/** The `authorization` header value for one request. */
export async function prove(
  keys: Keys,
  method: string,
  path: string,
  body: Uint8Array<ArrayBuffer>,
  now: number,
): Promise<string> {
  const ts = Math.round(now);
  const nonce = b64u(random(16));
  const sig = new Uint8Array(
    await crypto.subtle.sign("Ed25519", keys.sign, await message(method, path, ts, nonce, body)),
  );
  return `Keep ${ts}.${nonce}.${b64u(sig)}`;
}

export interface Proof {
  ts: number;
  nonce: string;
  sig: Uint8Array<ArrayBuffer>;
}

export function readProof(header: string | null): Proof | null {
  const m = /^Keep (\d{1,16})\.([A-Za-z0-9_-]{22})\.([A-Za-z0-9_-]{86})$/.exec(header ?? "");
  if (!m) return null;
  try {
    return { ts: Number(m[1]), nonce: m[2] as string, sig: unb64u(m[3] as string) };
  } catch {
    return null;
  }
}

/** True when `proof` was made by the holder of `publicKey` for exactly this request. Does not judge the time. */
export async function checkProof(
  publicKey: Uint8Array<ArrayBuffer>,
  method: string,
  path: string,
  body: Uint8Array<ArrayBuffer>,
  proof: Proof,
): Promise<boolean> {
  try {
    const key = await crypto.subtle.importKey("raw", publicKey, { name: "Ed25519" }, false, ["verify"]);
    return await crypto.subtle.verify(
      "Ed25519",
      key,
      proof.sig,
      await message(method, path, proof.ts, proof.nonce, body),
    );
  } catch {
    return false;
  }
}

/** A fixed public key (RFC 8032's first test key) to check against when a vault doesn't exist, so both cases take the same work. */
export const STAND_IN_KEY = unb64u("11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo");
