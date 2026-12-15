import { describe, expect, it } from 'vitest';
import { checkVectors, probeSupport } from '../src/index.ts';
import { vectors } from './vectors.ts';

describe('in workerd, webcrypto_modern_algorithms on', () => {
  it('native KEM/ChaCha/HKDF-384 and X-Wing combiner', async () => {
    const p = await probeSupport();
    expect(p.kem.roundTrip && p.chacha.roundTrip && p.hkdf384.roundTrip).toBe(true);
    expect(p.combiner).toMatchObject({ publicFromSeedMatches: true, nativeEncapNobleDecap: true, nobleEncapNativeDecap: true });
  });
  it('passes every vector on the native path', async () => {
    const res = await checkVectors(vectors, { kem: 'native', chacha: 'native', hkdf: 'native' });
    expect(res.filter((r) => !r.ok)).toEqual([]);
    expect(res.filter((r) => r.name.startsWith('seal')).every((r) => r.used?.kem === 'native')).toBe(true);
  });
});
