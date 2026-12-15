// esbuild bundles of src/ for Chromium and for size measurement.
import { build } from 'esbuild';
import { fileURLToPath } from 'node:url';

export const SRC_INDEX = fileURLToPath(new URL('../src/index.ts', import.meta.url));

export async function bundleForBrowser(): Promise<string> {
  const r = await build({ entryPoints: [SRC_INDEX], bundle: true, format: 'iife', globalName: 'T3', platform: 'browser', target: 'es2022', write: false });
  return r.outputFiles[0]!.text;
}
