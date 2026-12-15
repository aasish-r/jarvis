import { describe, expect, it } from 'vitest';
import { SUITES, checkVectors, kemPublicFromSeed, open, probeSupport, seal, utf8 } from '../src/index.ts';
import { vectors } from './vectors.ts';

describe('in workerd, default flags (no webcrypto_modern_algorithms)', () => {
  it('has no native KEM or ChaCha20-Poly1305, but has HKDF-SHA-384', async () => {
    const p = await probeSupport();
    expect(p.kem.roundTrip).toBe(false);
    expect(p.chacha.roundTrip).toBe(false);
    expect(p.hkdf384.roundTrip).toBe(true);
  });
  it('passes every vector on the noble fallback (auto)', async () => {
    const res = await checkVectors(vectors);
    expect(res.filter((r) => !r.ok)).toEqual([]);
    expect(res.filter((r) => r.name.startsWith('seal')).every((r) => r.used?.kem === 'noble')).toBe(true);
  });
  it('fails closed when native is demanded, never downgrades', async () => {
    const seed = crypto.getRandomValues(new Uint8Array(32));
    const args = { suite: SUITES[0], recipientPublic: kemPublicFromSeed(seed), keyId: 'seal:amk:1', plaintext: utf8('x'), extraAad: utf8('') };
    await expect(seal(args, { kem: 'native' })).rejects.toThrow('fail closed');
    const env = await seal(args);
    await expect(open({ envelope: env, recipientSeed: seed, keyId: 'seal:amk:1', extraAad: utf8('') }, { chacha: 'native' })).rejects.toThrow('fail closed');
  });
});
