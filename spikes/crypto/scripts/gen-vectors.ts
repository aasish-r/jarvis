// Generates contracts/vectors/{field,wrap,seal}.json.
//   node scripts/gen-vectors.ts                    # field+wrap from TS, seal from workerd + Chromium (native paths)
//   node scripts/gen-vectors.ts --android <file>   # ONLY replace the android-sealed entries in seal.json with the
//                                                  # ones the device wrote (android-seal.json pulled by AGP/adb)
// Android-sealed entries already in seal.json are kept by a full regeneration.
import { readFileSync } from 'node:fs';
import { loadVectors, writeVectors } from '../harness/files.ts';
import { openChromium, startServer } from '../harness/chromium.ts';
import { startWorkerd } from '../harness/workerd.ts';
import { SEAL_CASES, SUITES, type SealVector, checkVectors, makeFieldVectors, makeWrapVectors } from '../src/index.ts';

const NATIVE = { kem: 'native', chacha: 'native' } as const; // hkdf auto: see FINDINGS (Node info cap), native in workerd/Chromium

const argAndroid = process.argv.indexOf('--android');
const old = loadVectors();
let android: SealVector[] = old.seal.filter((v) => v.sealedBy === 'android');
if (argAndroid > 0) {
  android = JSON.parse(readFileSync(process.argv[argAndroid + 1]!, 'utf8'));
  if (!android.every((v) => v.sealedBy === 'android')) throw new Error('--android file must hold android-sealed vectors only');
}

if (argAndroid > 0) {
  const seal = [...old.seal.filter((v) => v.sealedBy !== 'android'), ...android];
  const bad = (await checkVectors({ field: [], wrap: [], seal })).filter((r) => !r.ok);
  if (bad.length) throw new Error('android vectors fail in Node: ' + JSON.stringify(bad));
  writeVectors('seal.json', seal);
  console.log(`merged ${android.length} android-sealed vectors; seal.json now ${seal.length}; all open in Node`);
  process.exit(0);
}

const field = await makeFieldVectors();
const wrap = await makeWrapVectors();

const seal: SealVector[] = [];
const wd = await startWorkerd();
try {
  for (const suite of SUITES) for (const c of SEAL_CASES) {
    const r = await fetch(wd.url + '/seal', { method: 'POST', body: JSON.stringify({ suite, ...c, backends: NATIVE }) });
    const j = (await r.json()) as { vector: SealVector; used: { kem: string; hkdf: string } ; error?: string };
    if (!r.ok) throw new Error('workerd seal failed: ' + j.error);
    if (j.used.kem !== 'native' || j.used.hkdf !== 'native') throw new Error('workerd did not use native KEM/HKDF');
    seal.push(j.vector);
  }
} finally { await wd.stop(); }

const srv = await startServer();
const cr = await openChromium(srv.url, 'chromium');
if (!cr) throw new Error('Playwright Chromium not installed (npx playwright install chromium)');
try {
  for (const suite of SUITES) for (const c of SEAL_CASES) {
    const j = await cr.page.evaluate(async ([suite, c, b]) => {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const T3 = (globalThis as any).T3; const used: any = {};
      const vector = await T3.makeSealVector(suite, c.purpose, c.plaintext, 'chromium', b, used);
      return { vector, used };
    }, [suite, c, NATIVE] as const);
    if (j.used.kem !== 'native' || j.used.hkdf !== 'native') throw new Error('chromium did not use native KEM/HKDF');
    seal.push(j.vector as SealVector);
  }
} finally { await cr.browser.close(); await srv.close(); }

seal.push(...android);
const all = { field, wrap, seal };
const res = await checkVectors(all);
const bad = res.filter((r) => !r.ok);
if (bad.length) throw new Error('generated vectors fail in Node: ' + JSON.stringify(bad));
writeVectors('field.json', field);
writeVectors('wrap.json', wrap);
writeVectors('seal.json', seal);
console.log(`wrote field=${field.length} wrap=${wrap.length} seal=${seal.length} (android=${android.length}); all pass in Node`);
