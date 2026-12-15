// Chromium via Playwright (bundled Chromium; system Chrome too if installed).
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { CHANNELS, openChromium, startServer } from '../harness/chromium.ts';
import { loadVectors, writeResult } from '../harness/files.ts';
import { SUITES, type SealVector, checkVectors, makeSealVector } from '../src/index.ts';

const v = loadVectors();
let srv: Awaited<ReturnType<typeof startServer>>;
beforeAll(async () => { srv = await startServer(); });
afterAll(async () => { await srv?.close(); });

for (const { label, channel } of CHANNELS) {
  describe(label, () => {
    let s: Awaited<ReturnType<typeof openChromium>>;
    beforeAll(async () => { s = await openChromium(srv.url, channel); });
    afterAll(async () => { await s?.browser.close(); });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any

    it('probe', async (ctx) => {
      if (!s) { writeResult(`probe-${label}.json`, { installed: false }); ctx.skip(); return; }
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const p = await s.page.evaluate(() => (globalThis as any).T3.probeSupport());
      writeResult(`probe-${label}.json`, { browserVersion: s.browser.version(), ...p });
      expect(p.kem.roundTrip).toBe(true);
      expect(p.chacha.roundTrip).toBe(true);
      expect(p.hkdf384.roundTrip).toBe(true);
      expect(p.combiner).toMatchObject({ publicFromSeedMatches: true, nativeEncapNobleDecap: true, nobleEncapNativeDecap: true });
    });
    for (const [bl, b] of [['native', { kem: 'native', chacha: 'native', hkdf: 'native' }], ['noble', { kem: 'noble', chacha: 'noble', hkdf: 'noble' }]] as const) {
      it(`passes every vector (${bl})`, async (ctx) => {
        if (!s) { ctx.skip(); return; }
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const res = await s.page.evaluate(([vv, bb]) => (globalThis as any).T3.checkVectors(vv, bb), [v, b] as const);
        expect(res.filter((r: { ok: boolean }) => !r.ok)).toEqual([]);
        expect(res.length).toBe(v.field.length + v.wrap.length + v.seal.length);
      });
    }
    it('Chromium seals -> Node opens, Node seals -> Chromium opens', async (ctx) => {
      if (!s) { ctx.skip(); return; }
      for (const suite of SUITES) {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const fromBrowser = (await s.page.evaluate(([su]) => (globalThis as any).T3.makeSealVector(su, 'fresh', 'fresh ☕', 'chromium', { kem: 'native' }), [suite] as const)) as SealVector;
        expect((await checkVectors({ field: [], wrap: [], seal: [fromBrowser] })).every((r) => r.ok)).toBe(true);
        const fromNode = await makeSealVector(suite, 'fresh', 'fresh 🙂', 'chromium', { kem: 'noble' });
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const res = await s.page.evaluate(([x]) => (globalThis as any).T3.checkVectors({ field: [], wrap: [], seal: [x] }, { kem: 'native' }), [fromNode] as const);
        expect(res.every((r: { ok: boolean }) => r.ok)).toBe(true);
      }
    });
  });
}
