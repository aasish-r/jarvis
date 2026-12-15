// crypto.md §1: wrapping keys (AES-256-GCM) and the passkey-PRF KEK.
import { b64u, unb64u, utf8 } from './b64u.ts';
import { aesGcm } from './primitives.ts';

const KEY_ID = /^[a-z]+:[a-z]+:[0-9]+$/; // <kind>:<category or "amk">:<version>; never contains "."

export function checkKeyId(id: string): string {
  if (!KEY_ID.test(id)) throw new Error('bad keyId');
  return id;
}

export const wrapAad = (userId: string, wrappedKeyId: string, kekId: string) =>
  utf8('jarvis-wrap-v1|' + userId + '|' + wrappedKeyId + '|' + kekId);

export interface WrapInput {
  kek: Uint8Array | CryptoKey; kekId: string; userId: string; wrappedKeyId: string; key: Uint8Array;
  /** Only for deterministic test vectors. Production always draws a fresh IV. */
  iv?: Uint8Array;
}

export async function wrapKey(i: WrapInput): Promise<string> {
  checkKeyId(i.kekId); checkKeyId(i.wrappedKeyId);
  const iv = i.iv ?? crypto.getRandomValues(new Uint8Array(12));
  const ct = await aesGcm('enc', i.kek, iv, i.key, wrapAad(i.userId, i.wrappedKeyId, i.kekId));
  return 'w1.' + i.kekId + '.' + b64u(iv) + '.' + b64u(ct);
}

export interface UnwrapInput { kek: Uint8Array | CryptoKey; kekId: string; userId: string; wrappedKeyId: string; stored: string }

export async function unwrapKey(i: UnwrapInput): Promise<Uint8Array> {
  const p = i.stored.split('.');
  if (p.length !== 4 || p[0] !== 'w1') throw new Error('bad wrapped key format');
  if (p[1] !== i.kekId) throw new Error('kekId mismatch');
  const iv = unb64u(p[2]!);
  if (iv.length !== 12) throw new Error('bad iv length');
  return aesGcm('dec', i.kek, iv, unb64u(p[3]!), wrapAad(i.userId, i.wrappedKeyId, checkKeyId(i.kekId)));
}

// ---- KEK from a passkey PRF ------------------------------------------------
export async function prfEvalInput(): Promise<Uint8Array> {
  return new Uint8Array(await crypto.subtle.digest('SHA-256', utf8('jarvis-prf-v1') as Uint8Array<ArrayBuffer>));
}

/** Returns a non-extractable AES-GCM CryptoKey; the raw KEK never leaves WebCrypto. */
export async function kekFromPrf(prfOutput: Uint8Array, credentialId: Uint8Array): Promise<CryptoKey> {
  const ikm = await crypto.subtle.importKey('raw', new Uint8Array(prfOutput), 'HKDF', false, ['deriveKey']);
  return crypto.subtle.deriveKey(
    { name: 'HKDF', hash: 'SHA-256', salt: utf8('jarvis-prf-kek') as Uint8Array<ArrayBuffer>, info: utf8('amk-wrap|' + b64u(credentialId)) as Uint8Array<ArrayBuffer> },
    ikm, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
}
