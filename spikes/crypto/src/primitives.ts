// Primitive backends: native WebCrypto where the runtime has it, otherwise a
// vetted pure-JS implementation of the SAME algorithm (noble). There is no
// classical-only path anywhere in this file: the only KEM is MLKEM768-X25519
// (X-Wing), and if neither native nor noble can run it, the call throws.
import { ml_kem768_x25519 } from '@noble/post-quantum/hybrid.js';
import { chacha20poly1305 } from '@noble/ciphers/chacha.js';
import { hkdf } from '@noble/hashes/hkdf.js';
import { sha384 } from '@noble/hashes/sha2.js';
import { equalBytes } from './b64u.ts';

export type Impl = 'native' | 'noble';
export type Choice = 'auto' | Impl;
export interface Backends { kem?: Choice; chacha?: Choice; hkdf?: Choice }
export interface UsedBackends { kem?: Impl; aead?: Impl | 'native-aesgcm'; hkdf?: Impl }

export const KEM_ALG = 'MLKEM768-X25519';
export const KEM_PUBLIC_LEN = 1216;
export const KEM_SEED_LEN = 32;
export const KEM_CAPSULE_LEN = 1120;

// WebCrypto "Modern Algorithms" methods are not in lib.dom yet.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const subtle = (): any => globalThis.crypto.subtle;
const buf = (u: Uint8Array): Uint8Array<ArrayBuffer> => new Uint8Array(u) as Uint8Array<ArrayBuffer>;

// ---- capability detection: a full round-trip, cached per runtime ----------
const cache = new Map<string, Promise<boolean>>();
function once(k: string, f: () => Promise<boolean>): Promise<boolean> {
  let p = cache.get(k);
  if (!p) { p = f().catch(() => false); cache.set(k, p); }
  return p;
}

export function nativeKemWorks(): Promise<boolean> {
  return once('kem', async () => {
    const s = subtle();
    if (typeof s.encapsulateBits !== 'function' || typeof s.decapsulateBits !== 'function') return false;
    const seed = crypto.getRandomValues(new Uint8Array(KEM_SEED_LEN));
    const priv = await s.importKey('raw-seed', seed, { name: KEM_ALG }, false, ['decapsulateBits']);
    const pub = await s.importKey('raw-public', ml_kem768_x25519.keygen(seed).publicKey, { name: KEM_ALG }, false, ['encapsulateBits']);
    const e = await s.encapsulateBits({ name: KEM_ALG }, pub);
    const ss = new Uint8Array(await s.decapsulateBits({ name: KEM_ALG }, priv, e.ciphertext));
    return e.ciphertext.byteLength === KEM_CAPSULE_LEN && equalBytes(new Uint8Array(e.sharedKey), ss);
  });
}

export function nativeChachaWorks(): Promise<boolean> {
  return once('chacha', async () => {
    const k = await subtle().importKey('raw-secret', new Uint8Array(32), { name: 'ChaCha20-Poly1305' }, false, ['encrypt', 'decrypt']);
    const iv = new Uint8Array(12);
    const ct = new Uint8Array(await subtle().encrypt({ name: 'ChaCha20-Poly1305', iv, additionalData: new Uint8Array(1) }, k, new Uint8Array(3)));
    // RFC 8439 shape check against noble so a broken native impl is not trusted.
    return equalBytes(ct, chacha20poly1305(new Uint8Array(32), iv, new Uint8Array(1)).encrypt(new Uint8Array(3)));
  });
}

export function nativeHkdf384Works(): Promise<boolean> {
  return once('hkdf', async () => {
    const ikm = new Uint8Array(32).fill(7), info = new Uint8Array(1300).fill(1);
    return equalBytes(await hkdf384Native(ikm, info), hkdf(sha384, ikm, new Uint8Array(0), info, 32));
  });
}

async function pick(choice: Choice | undefined, works: () => Promise<boolean>, what: string): Promise<Impl> {
  const c = choice ?? 'auto';
  if (c === 'noble') return 'noble';
  if (await works()) return 'native';
  if (c === 'native') throw new Error(`native ${what} unavailable (fail closed)`);
  return 'noble';
}

// ---- KEM -------------------------------------------------------------------
export async function kemEncapsulate(pub: Uint8Array, b: Backends, used: UsedBackends) {
  if (pub.length !== KEM_PUBLIC_LEN) throw new Error('bad recipient public key length');
  const impl = (used.kem = await pick(b.kem, nativeKemWorks, KEM_ALG));
  if (impl === 'native') {
    const k = await subtle().importKey('raw-public', buf(pub), { name: KEM_ALG }, false, ['encapsulateBits']);
    const e = await subtle().encapsulateBits({ name: KEM_ALG }, k);
    return { sharedSecret: new Uint8Array(e.sharedKey), capsule: new Uint8Array(e.ciphertext) };
  }
  const e = ml_kem768_x25519.encapsulate(pub);
  return { sharedSecret: e.sharedSecret, capsule: e.cipherText };
}

export async function kemDecapsulate(seed: Uint8Array, capsule: Uint8Array, b: Backends, used: UsedBackends) {
  if (seed.length !== KEM_SEED_LEN) throw new Error('bad recipient seed length');
  if (capsule.length !== KEM_CAPSULE_LEN) throw new Error('bad capsule length');
  const impl = (used.kem = await pick(b.kem, nativeKemWorks, KEM_ALG));
  if (impl === 'native') {
    const k = await subtle().importKey('raw-seed', buf(seed), { name: KEM_ALG }, false, ['decapsulateBits']);
    return new Uint8Array(await subtle().decapsulateBits({ name: KEM_ALG }, k, buf(capsule)));
  }
  return ml_kem768_x25519.decapsulate(capsule, seed);
}

export function kemPublicFromSeed(seed: Uint8Array): Uint8Array {
  return ml_kem768_x25519.keygen(seed).publicKey;
}

// ---- HKDF-SHA-384 ----------------------------------------------------------
async function hkdf384Native(ikm: Uint8Array, info: Uint8Array): Promise<Uint8Array> {
  const k = await subtle().importKey('raw', buf(ikm), 'HKDF', false, ['deriveBits']);
  return new Uint8Array(await subtle().deriveBits({ name: 'HKDF', hash: 'SHA-384', salt: new Uint8Array(0), info: buf(info) }, k, 256));
}

export async function hkdfSha384(ikm: Uint8Array, info: Uint8Array, b: Backends, used: UsedBackends): Promise<Uint8Array> {
  const impl = (used.hkdf = await pick(b.hkdf, nativeHkdf384Works, 'HKDF-SHA-384'));
  return impl === 'native' ? hkdf384Native(ikm, info) : hkdf(sha384, ikm, new Uint8Array(0), info, 32);
}

// ---- AEADs -------------------------------------------------------------------
export async function aesGcm(dir: 'enc' | 'dec', key: Uint8Array | CryptoKey, iv: Uint8Array, data: Uint8Array, aad: Uint8Array): Promise<Uint8Array> {
  if (iv.length !== 12) throw new Error('bad iv length');
  const k = key instanceof Uint8Array
    ? await subtle().importKey('raw', buf(key), { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt'])
    : key;
  if (key instanceof Uint8Array && key.length !== 32) throw new Error('AES key must be 256 bits');
  const alg = { name: 'AES-GCM', iv: buf(iv), additionalData: buf(aad), tagLength: 128 };
  return new Uint8Array(dir === 'enc' ? await subtle().encrypt(alg, k, buf(data)) : await subtle().decrypt(alg, k, buf(data)));
}

export async function chacha(dir: 'enc' | 'dec', key: Uint8Array, iv: Uint8Array, data: Uint8Array, aad: Uint8Array, b: Backends, used: UsedBackends): Promise<Uint8Array> {
  if (key.length !== 32 || iv.length !== 12) throw new Error('bad chacha key/iv');
  const impl = (used.aead = await pick(b.chacha, nativeChachaWorks, 'ChaCha20-Poly1305'));
  if (impl === 'native') {
    const k = await subtle().importKey('raw-secret', buf(key), { name: 'ChaCha20-Poly1305' }, false, ['encrypt', 'decrypt']);
    const alg = { name: 'ChaCha20-Poly1305', iv: buf(iv), additionalData: buf(aad) };
    return new Uint8Array(dir === 'enc' ? await subtle().encrypt(alg, k, buf(data)) : await subtle().decrypt(alg, k, buf(data)));
  }
  const c = chacha20poly1305(key, iv, aad);
  return dir === 'enc' ? c.encrypt(data) : c.decrypt(data);
}
