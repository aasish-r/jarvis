// Node 24 runs the same vectors (native where Node has it, noble otherwise) and records its probe.
import { describe, expect, it } from 'vitest';
import { loadVectors, writeResult } from '../harness/files.ts';
import { SUITES, checkVectors, kemPublicFromSeed, probeSupport, seal, utf8 } from '../src/index.ts';

const rnd = (n: number) => crypto.getRandomValues(new Uint8Array(n));

const v = loadVectors();

describe('Node 24', () => {
  it('has vectors from every sealer', () => {
    expect(v.field.length).toBeGreaterThan(0);
    expect(v.wrap.length).toBeGreaterThan(0);
    const by = new Set(v.seal.map((s) => s.sealedBy));
    for (const s of ['workerd', 'chromium', 'android']) expect(by, `seal.json has no ${s}-sealed vectors`).toContain(s);
  });
  it('probe: native MLKEM768-X25519 is X-Wing', async () => {
    const p = await probeSupport();
    writeResult('probe-node.json', { runtime: `node ${process.version}`, openssl: process.versions.openssl, ...p });
    expect(p.kem.roundTrip).toBe(true);
    expect(p.combiner).toMatchObject({ publicFromSeedMatches: true, nativeEncapNobleDecap: true, nobleEncapNativeDecap: true });
  });
  for (const [label, b] of [['auto', {}], ['noble', { kem: 'noble', chacha: 'noble', hkdf: 'noble' }]] as const) {
    it(`passes every vector (${label})`, async () => {
      const res = await checkVectors(v, b);
      expect(res.filter((r) => !r.ok)).toEqual([]);
      expect(res.length).toBe(v.field.length + v.wrap.length + v.seal.length);
    });
  }
});

describe('runtime quirks', () => {
  it('Node: native HKDF rejects info > 1024 bytes, so hkdf:native fails closed', async () => {
    const k = await crypto.subtle.importKey('raw', rnd(32), 'HKDF', false, ['deriveBits']);
    await expect(crypto.subtle.deriveBits({ name: 'HKDF', hash: 'SHA-384', salt: new Uint8Array(0), info: new Uint8Array(1025) }, k, 256)).rejects.toThrow(/1024/);
    const seed = rnd(32);
    await expect(seal({ suite: SUITES[1], recipientPublic: kemPublicFromSeed(seed), keyId: 'seal:amk:1', plaintext: utf8('x'), extraAad: utf8('') }, { hkdf: 'native' })).rejects.toThrow('fail closed');
  });
});

