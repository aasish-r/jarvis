import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import type { FieldVector, SealVector, Vectors, WrapVector } from '../src/vectors.ts';

export const VECTOR_DIR = fileURLToPath(new URL('../../contracts/vectors/', import.meta.url));
export const RESULTS_DIR = fileURLToPath(new URL('../results/', import.meta.url));

const read = <T>(name: string): T[] => (existsSync(VECTOR_DIR + name) ? JSON.parse(readFileSync(VECTOR_DIR + name, 'utf8')) : []);
export const loadVectors = (): Vectors => ({ field: read<FieldVector>('field.json'), wrap: read<WrapVector>('wrap.json'), seal: read<SealVector>('seal.json') });
export const writeVectors = (name: string, v: unknown[]) => writeFileSync(VECTOR_DIR + name, JSON.stringify(v, null, 2) + '\n');

/** Probe results only (booleans, versions); never keys or plaintext. */
export function writeResult(name: string, data: unknown) {
  mkdirSync(RESULTS_DIR, { recursive: true });
  writeFileSync(RESULTS_DIR + name, JSON.stringify(data, null, 2) + '\n');
}
