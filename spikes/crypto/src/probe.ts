// Native-support probe: SubtleCrypto.supports() plus a real round-trip per primitive,
// and the combiner check (native MLKEM768-X25519 vs noble X-Wing from one raw-seed).
import { ml_kem768_x25519 } from '@noble/post-quantum/hybrid.js';
import { equalBytes } from './b64u.ts';
import { KEM_ALG, nativeChachaWorks, nativeHkdf384Works, nativeKemWorks } from './primitives.ts';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const S = (): any => globalThis.crypto.subtle;
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const SC = (): any => (globalThis as any).SubtleCrypto;

function supports(op: string, alg: unknown, len?: number): boolean | 'no-supports-api' | string {
  try {
    if (typeof SC()?.supports !== 'function') return 'no-supports-api';
    return len === undefined ? SC().supports(op, alg) : SC().supports(op, alg, len);
  } catch (e) { return 'throws: ' + (e as Error).message; }
}

export interface ProbeResult {
  userAgent: string;
  kem: { supports: Record<string, unknown>; roundTrip: boolean };
  chacha: { supports: Record<string, unknown>; roundTrip: boolean };
  hkdf384: { supports: Record<string, unknown>; shortInfo: boolean | string; roundTrip: boolean };
  combiner: CombinerResult | { skipped: string };
}

export interface CombinerResult {
  publicFromSeedMatches: boolean; nativeEncapNobleDecap: boolean; nobleEncapNativeDecap: boolean;
  rawSeedExport: boolean | string; rawPublicExport: boolean | string;
}

export async function combinerCheck(): Promise<CombinerResult> {
  const s = S(), A = { name: KEM_ALG };
  const seed = crypto.getRandomValues(new Uint8Array(32));
  const nk = ml_kem768_x25519.keygen(seed);
  const priv = await s.importKey('raw-seed', seed, A, true, ['decapsulateBits']);
  const pubKey = await s.getPublicKey(priv, ['encapsulateBits']);
  let rawPublicExport: boolean | string = false, rawSeedExport: boolean | string = false, nativePub: Uint8Array;
  try { nativePub = new Uint8Array(await s.exportKey('raw-public', pubKey)); rawPublicExport = true; }
  catch (e) { rawPublicExport = (e as Error).message; const j = await s.exportKey('jwk', pubKey); nativePub = Uint8Array.from(atob(j.pub.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0)); }
  try { rawSeedExport = equalBytes(new Uint8Array(await s.exportKey('raw-seed', priv)), seed); } catch (e) { rawSeedExport = (e as Error).message; }
  const e1 = await s.encapsulateBits(A, await s.importKey('raw-public', nk.publicKey, A, false, ['encapsulateBits']));
  const nativeEncapNobleDecap = equalBytes(new Uint8Array(e1.sharedKey), ml_kem768_x25519.decapsulate(new Uint8Array(e1.ciphertext), seed));
  const e2 = ml_kem768_x25519.encapsulate(nk.publicKey);
  const nobleEncapNativeDecap = equalBytes(e2.sharedSecret, new Uint8Array(await s.decapsulateBits(A, priv, e2.cipherText)));
  return { publicFromSeedMatches: equalBytes(nativePub, nk.publicKey), nativeEncapNobleDecap, nobleEncapNativeDecap, rawSeedExport, rawPublicExport };
}

async function hkdfShortInfo(): Promise<boolean | string> {
  try {
    const k = await S().importKey('raw', new Uint8Array(32), 'HKDF', false, ['deriveBits']);
    return (await S().deriveBits({ name: 'HKDF', hash: 'SHA-384', salt: new Uint8Array(0), info: new Uint8Array(64) }, k, 256)).byteLength === 32;
  } catch (e) { return (e as Error).message; }
}

export async function probeSupport(): Promise<ProbeResult> {
  const kemRT = await nativeKemWorks();
  return {
    userAgent: (globalThis as { navigator?: { userAgent?: string } }).navigator?.userAgent ?? 'unknown',
    kem: {
      supports: {
        generateKey: supports('generateKey', KEM_ALG), encapsulateBits: supports('encapsulateBits', KEM_ALG),
        decapsulateBits: supports('decapsulateBits', KEM_ALG), importKey: supports('importKey', KEM_ALG),
        'ML-KEM-768.encapsulateBits': supports('encapsulateBits', 'ML-KEM-768'),
      },
      roundTrip: kemRT,
    },
    chacha: {
      supports: { encrypt: supports('encrypt', { name: 'ChaCha20-Poly1305', iv: new Uint8Array(12) }), importKey: supports('importKey', 'ChaCha20-Poly1305') },
      roundTrip: await nativeChachaWorks(),
    },
    hkdf384: {
      supports: { deriveBits: supports('deriveBits', { name: 'HKDF', hash: 'SHA-384', salt: new Uint8Array(0), info: new Uint8Array(0) }, 256) },
      shortInfo: await hkdfShortInfo(),
      // roundTrip uses a 1300-byte info, the size the contract's seal AAD actually has.
      roundTrip: await nativeHkdf384Works(),
    },
    combiner: kemRT ? await combinerCheck() : { skipped: 'no native KEM' },
  };
}
