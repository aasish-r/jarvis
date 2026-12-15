// crypto.md §3: sealed envelope to the user's MLKEM768-X25519 public key.
import { b64u, concat, fromUtf8, len32, unb64u, utf8 } from './b64u.ts';
import { type Backends, type UsedBackends, aesGcm, chacha, hkdfSha384, kemDecapsulate, kemEncapsulate } from './primitives.ts';
import { checkKeyId } from './wrap.ts';

export const SUITES = ['mlkem768-x25519-hkdf-sha384-chacha20poly1305', 'mlkem768-x25519-hkdf-sha384-aes256gcm'] as const;
export type Suite = (typeof SUITES)[number];
export interface Envelope { h: string; c: string; iv: string; ct: string }

function checkSuite(s: unknown): Suite {
  if (typeof s !== 'string' || !(SUITES as readonly string[]).includes(s)) throw new Error('suite not allowed');
  return s as Suite;
}

export const sealAad = (header: Uint8Array, capsule: Uint8Array, extraAad: Uint8Array) =>
  concat(len32(header), header, len32(capsule), capsule, extraAad);

async function aead(dir: 'enc' | 'dec', suite: Suite, key: Uint8Array, iv: Uint8Array, data: Uint8Array, aad: Uint8Array, b: Backends, used: UsedBackends) {
  if (suite === 'mlkem768-x25519-hkdf-sha384-chacha20poly1305') return chacha(dir, key, iv, data, aad, b, used);
  used.aead = 'native-aesgcm';
  return aesGcm(dir, key, iv, data, aad);
}

export interface SealInput { suite: Suite; recipientPublic: Uint8Array; keyId: string; plaintext: Uint8Array; extraAad: Uint8Array }

export async function seal(i: SealInput, b: Backends = {}, used: UsedBackends = {}): Promise<Envelope> {
  const suite = checkSuite(i.suite);
  const header = utf8(JSON.stringify({ version: 1, suite, keyId: checkKeyId(i.keyId) }));
  const { sharedSecret, capsule } = await kemEncapsulate(i.recipientPublic, b, used);
  const aad = sealAad(header, capsule, i.extraAad);
  const key = await hkdfSha384(sharedSecret, aad, b, used);
  sharedSecret.fill(0);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await aead('enc', suite, key, iv, i.plaintext, aad, b, used);
  key.fill(0);
  return { h: b64u(header), c: b64u(capsule), iv: b64u(iv), ct: b64u(ct) };
}

export interface OpenInput {
  envelope: Envelope;
  /** The pinned recipient record: its raw-seed private key and keyId. */
  recipientSeed: Uint8Array; keyId: string;
  extraAad: Uint8Array;
  /** Optional narrower allowlist (subset of SUITES). */
  suites?: readonly Suite[];
}

export async function open(i: OpenInput, b: Backends = {}, used: UsedBackends = {}): Promise<Uint8Array> {
  const e = i.envelope;
  if (!e || typeof e.h !== 'string' || typeof e.c !== 'string' || typeof e.iv !== 'string' || typeof e.ct !== 'string') throw new Error('bad envelope');
  const header = unb64u(e.h);
  const h = JSON.parse(fromUtf8(header)) as Record<string, unknown>;
  if (h === null || typeof h !== 'object' || Object.keys(h).sort().join(',') !== 'keyId,suite,version') throw new Error('bad header fields');
  if (h.version !== 1) throw new Error('unsupported version');
  const suite = checkSuite(h.suite);
  if (i.suites && !i.suites.includes(suite)) throw new Error('suite not allowed for this recipient');
  if (h.keyId !== i.keyId) throw new Error('keyId mismatch');
  const capsule = unb64u(e.c), iv = unb64u(e.iv);
  if (iv.length !== 12) throw new Error('bad iv length');
  const ss = await kemDecapsulate(i.recipientSeed, capsule, b, used);
  const aad = sealAad(header, capsule, i.extraAad);
  const key = await hkdfSha384(ss, aad, b, used);
  ss.fill(0);
  try { return await aead('dec', suite, key, iv, unb64u(e.ct), aad, b, used); } finally { key.fill(0); }
}
