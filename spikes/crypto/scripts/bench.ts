// Rough per-operation cost of seal/open, native vs noble, in Node 24 (a proxy for the
// Worker CPU budget; workerd freezes timers during execution so it cannot time itself).
import { SUITES, kemPublicFromSeed, open, seal, utf8 } from '../src/index.ts';
import { writeResult } from '../harness/files.ts';

const seed = crypto.getRandomValues(new Uint8Array(32)), pub = kemPublicFromSeed(seed), extraAad = utf8('jarvis-seal-v1|u|bench');
const pt = utf8('x'.repeat(1024));
const out: Record<string, { seal_ms: number; open_ms: number }> = {};
for (const [label, b] of [['native KEM+AEAD (noble HKDF, Node cap)', { kem: 'native', chacha: 'native' }], ['all noble', { kem: 'noble', chacha: 'noble', hkdf: 'noble' }]] as const) {
  const N = 50; let ts = 0, to = 0;
  for (let i = 0; i < N + 5; i++) {
    let t = performance.now();
    const env = await seal({ suite: SUITES[0], recipientPublic: pub, keyId: 'seal:amk:1', plaintext: pt, extraAad }, b);
    const a = performance.now() - t; t = performance.now();
    await open({ envelope: env, recipientSeed: seed, keyId: 'seal:amk:1', extraAad }, b);
    const c = performance.now() - t;
    if (i >= 5) { ts += a; to += c; }
  }
  out[label] = { seal_ms: +(ts / N).toFixed(2), open_ms: +(to / N).toFixed(2) };
}
writeResult('bench-node.json', { node: process.version, cpu: (await import('node:os')).cpus()[0]?.model, ...out });
console.log(out);
