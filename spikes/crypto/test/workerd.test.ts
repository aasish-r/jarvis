// workerd (latest compat date + webcrypto_modern_algorithms) via `wrangler dev`.
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { loadVectors, writeResult } from '../harness/files.ts';
import { startWorkerd } from '../harness/workerd.ts';
import { SUITES, type SealVector, checkVectors } from '../src/index.ts';

const v = loadVectors();
let wd: Awaited<ReturnType<typeof startWorkerd>>;
beforeAll(async () => { wd = await startWorkerd(); });
afterAll(async () => { await wd?.stop(); });

const post = async (path: string, body: unknown) => {
  const r = await fetch(wd.url + path, { method: 'POST', body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(JSON.stringify(j));
  return j;
};

describe('workerd (wrangler dev)', () => {
  it('probe: native KEM, ChaCha20-Poly1305 and HKDF-SHA-384, X-Wing combiner', async () => {
    const p = await (await fetch(wd.url + '/probe')).json();
    writeResult('probe-workerd.json', { runtime: wd.workerdVersion, compatibilityDate: '2026-12-08', compatibilityFlags: ['webcrypto_modern_algorithms'], ...p });
    expect(p.kem.roundTrip).toBe(true);
    expect(p.chacha.roundTrip).toBe(true);
    expect(p.hkdf384.roundTrip).toBe(true);
    expect(p.combiner).toMatchObject({ publicFromSeedMatches: true, nativeEncapNobleDecap: true, nobleEncapNativeDecap: true });
  });
  for (const [label, b] of [['native', { kem: 'native', chacha: 'native', hkdf: 'native' }], ['noble', { kem: 'noble', chacha: 'noble', hkdf: 'noble' }]] as const) {
    it(`passes every vector (${label})`, async () => {
      const res = (await post('/check', { vectors: v, backends: b })) as Array<{ ok: boolean }>;
      expect(res.filter((r) => !r.ok)).toEqual([]);
      expect(res.length).toBe(v.field.length + v.wrap.length + v.seal.length);
    });
  }
  it('a fresh workerd seal opens in Node', async () => {
    for (const suite of SUITES) {
      const { vector } = (await post('/seal', { suite, purpose: 'fresh', plaintext: 'fresh ☕', backends: { kem: 'native' } })) as { vector: SealVector };
      const res = await checkVectors({ field: [], wrap: [], seal: [vector] });
      expect(res.every((r) => r.ok)).toBe(true);
    }
  });
});
