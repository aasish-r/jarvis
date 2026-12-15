// Bundle-size cost of the noble fallbacks, minified and gzipped, for the Worker and the web page.
// "native-only" replaces the noble modules with throwing stubs, so the difference is the fallback cost.
import { build, type Plugin } from 'esbuild';
import { gzipSync } from 'node:zlib';
import { writeResult } from '../harness/files.ts';

const entry = `export { seal, open } from './src/seal.ts'; export { encryptField, decryptField } from './src/field.ts'; export { wrapKey, unwrapKey, kekFromPrf } from './src/wrap.ts';`;
const stub = (mods: RegExp): Plugin => ({
  name: 'stub', setup(b) {
    b.onResolve({ filter: mods }, (a) => (a.importer.includes('/crypto/src/') ? { path: a.path, namespace: 'stub' } : undefined));
    b.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({ contents: 'const no = () => { throw new Error("stub") }; export const ml_kem768_x25519 = { keygen: no, encapsulate: no, decapsulate: no }; export const chacha20poly1305 = no; export const hkdf = no; export const sha384 = no;', loader: 'js' }));
  },
});
// Only the imports src/ makes are stubbed; transitive noble imports stay intact.
const KEM = /^@noble\/post-quantum\/hybrid\.js$/, CIPH = /^@noble\/ciphers\/chacha\.js$/, HASH = /^@noble\/hashes\/(hkdf|sha2)\.js$/, ALL = new RegExp([KEM, CIPH, HASH].map((r) => r.source).join('|'));
const variants: Record<string, RegExp[]> = {
  'native-only': [ALL],
  'with all fallbacks (X-Wing + ChaCha + HKDF)': [],
  'with X-Wing fallback only': [CIPH, HASH],
  'with ChaCha20-Poly1305 fallback only': [KEM, HASH],
  'with HKDF-SHA-384 fallback only': [KEM, CIPH],
};
const targets = { worker: { platform: 'neutral' as const, conditions: ['workerd', 'worker', 'import'], mainFields: ['module', 'main'] }, web: { platform: 'browser' as const } };
const out: Record<string, Record<string, { minified: number; gzip: number }>> = {};
for (const [t, opts] of Object.entries(targets)) {
  out[t] = {};
  for (const [name, stubs] of Object.entries(variants)) {
    const r = await build({
      stdin: { contents: entry, resolveDir: process.cwd(), loader: 'ts' }, bundle: true, minify: true, format: 'esm', target: 'es2022', write: false,
      plugins: stubs.length ? [stub(new RegExp(stubs.map((s) => s.source).join('|')))] : [], ...opts,
    });
    const code = r.outputFiles[0]!.contents;
    out[t][name] = { minified: code.length, gzip: gzipSync(code, { level: 9 }).length };
  }
}
writeResult('bundle-size.json', out);
for (const [t, rows] of Object.entries(out)) {
  console.log(`\n${t}`);
  const base = rows['native-only']!;
  for (const [n, s] of Object.entries(rows)) console.log(`  ${n.padEnd(45)} ${(s.minified / 1024).toFixed(1)} KiB min, ${(s.gzip / 1024).toFixed(1)} KiB gz (+${((s.gzip - base.gzip) / 1024).toFixed(1)} KiB gz)`);
}
