// crypto.md §4 vector formats, deterministic generators and a checker that every
// TS runtime (Node, workerd, Chromium) runs.
import { b64u, equalBytes, fromUtf8, unb64u, utf8 } from './b64u.ts';
import { decryptField, encryptField } from './field.ts';
import { type Backends, type UsedBackends, kemPublicFromSeed } from './primitives.ts';
import { type Envelope, type Suite, open, seal } from './seal.ts';
import { unwrapKey, wrapKey } from './wrap.ts';

export interface FieldVector { dek: string; keyId: string; table: string; rowId: string; column: string; iv: string; plaintext: string; stored: string }
export interface WrapVector { kek: string; kekId: string; userId: string; wrappedKeyId: string; iv: string; key: string; stored: string }
export interface SealVector {
  suite: Suite; recipientSeed: string; recipientPublic: string; keyId: string; extraAad: string; plaintext: string;
  sealedBy: 'workerd' | 'chromium' | 'android'; envelope: Envelope;
}
export interface Vectors { field: FieldVector[]; wrap: WrapVector[]; seal: SealVector[] }

/** Deterministic test material: SHA-256("jarvis-t3-vector|" + label), truncated. Not secret. */
export async function material(label: string, len: number): Promise<Uint8Array> {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', utf8('jarvis-t3-vector|' + label) as Uint8Array<ArrayBuffer>));
  return d.slice(0, len);
}

export const VECTOR_USER = 'u_test_meera';
export const SEAL_KEY_ID = 'seal:amk:1';
export const sealExtraAad = (purpose: string) => utf8('jarvis-seal-v1|' + VECTOR_USER + '|' + purpose);
export const recipientSeed = () => material('recipient-seed', 32);

// Made-up plaintexts (canaries included on purpose: they must never appear in a vector's ciphertext form).
const FIELD_CASES: Array<[string, string, string, string, string]> = [
  // keyId, table, rowId, column, plaintext
  ['dek:tasks:1', 'tasks', 't_canary_1', 'title', 'Pay Rohan Iyer back for the Goa trip via meera.k92@okhdfcbank'],
  ['dek:tasks:1', 'tasks', 't_canary_1', 'notes', 'Card 4110739000499717 was charged twice; PAN BQKPR4821K needed for the refund form. Call 9845012347.'],
  ['dek:tasks:1', 'tasks', 't_canary_1', 'amountPaise', '1299000'],
  ['dek:tasks:1', 'tasks', 't_2', 'notes', ''],
  ['dek:journal:1', 'journal', 'j_1', 'body', 'Chai with Kavya ☕ — felt calmer. ₹240 at the café. नमस्ते 🙂'],
  ['dek:finance:2', 'transactions', 'x_1', 'payee', 'SURESH NAIK'],
];

export async function makeFieldVectors(): Promise<FieldVector[]> {
  const out: FieldVector[] = [];
  for (const [keyId, table, rowId, column, plaintext] of FIELD_CASES) {
    const dek = await material('dek|' + keyId, 32), iv = await material('field-iv|' + rowId + '|' + column, 12);
    const stored = await encryptField({ dek, keyId, table, rowId, column, plaintext, iv });
    out.push({ dek: b64u(dek), keyId, table, rowId, column, iv: b64u(iv), plaintext, stored });
  }
  return out;
}

const WRAP_CASES: Array<[string, string]> = [
  // kekId, wrappedKeyId
  ['amk:amk:1', 'dek:tasks:1'],
  ['amk:amk:1', 'dek:journal:1'],
  ['amk:amk:1', 'dek:finance:2'],
  ['prf:amk:1', 'amk:amk:1'],
  ['recovery:amk:1', 'amk:amk:1'],
];

export async function makeWrapVectors(): Promise<WrapVector[]> {
  const out: WrapVector[] = [];
  for (const [kekId, wrappedKeyId] of WRAP_CASES) {
    const kek = await material('kek|' + kekId, 32), key = await material('dek|' + wrappedKeyId, 32);
    const iv = await material('wrap-iv|' + kekId + '|' + wrappedKeyId, 12);
    const stored = await wrapKey({ kek, kekId, userId: VECTOR_USER, wrappedKeyId, key, iv });
    out.push({ kek: b64u(kek), kekId, userId: VECTOR_USER, wrappedKeyId, iv: b64u(iv), key: b64u(key), stored });
  }
  return out;
}

export const SEAL_CASES: Array<{ purpose: string; plaintext: string }> = [
  { purpose: 'bank-email', plaintext: 'HDFC alert: ₹1,299.00 debited from a/c 50100482193377 to SURESH NAIK. UPI ref 482193.' },
  { purpose: 'health-upload', plaintext: '{"steps":8421,"restingHr":61,"sleepMin":402}' },
  { purpose: 'empty', plaintext: '' },
];

export async function makeSealVector(suite: Suite, purpose: string, plaintext: string, sealedBy: SealVector['sealedBy'], b: Backends = {}, used: UsedBackends = {}): Promise<SealVector> {
  const seed = await recipientSeed(), pub = kemPublicFromSeed(seed), extra = sealExtraAad(purpose);
  const envelope = await seal({ suite, recipientPublic: pub, keyId: SEAL_KEY_ID, plaintext: utf8(plaintext), extraAad: extra }, b, used);
  return { suite, recipientSeed: b64u(seed), recipientPublic: b64u(pub), keyId: SEAL_KEY_ID, extraAad: b64u(extra), plaintext, sealedBy, envelope };
}

export interface CheckResult { name: string; ok: boolean; error?: string; used?: UsedBackends }

/** Runs every vector. Never logs keys or plaintext; only names and pass/fail. */
export async function checkVectors(v: Vectors, b: Backends = {}): Promise<CheckResult[]> {
  const res: CheckResult[] = [];
  const run = async (name: string, f: (used: UsedBackends) => Promise<void>) => {
    const used: UsedBackends = {};
    try { await f(used); res.push({ name, ok: true, used }); } catch (e) { res.push({ name, ok: false, error: (e as Error).message, used }); }
  };
  for (const [i, x] of v.field.entries()) {
    await run(`field[${i}] ${x.table}.${x.column}`, async () => {
      const pt = await decryptField({ dek: unb64u(x.dek), table: x.table, rowId: x.rowId, column: x.column, stored: x.stored });
      if (pt !== x.plaintext) throw new Error('plaintext mismatch');
      const again = await encryptField({ dek: unb64u(x.dek), keyId: x.keyId, table: x.table, rowId: x.rowId, column: x.column, plaintext: x.plaintext, iv: unb64u(x.iv) });
      if (again !== x.stored) throw new Error('re-encryption mismatch');
    });
  }
  for (const [i, x] of v.wrap.entries()) {
    await run(`wrap[${i}] ${x.wrappedKeyId} under ${x.kekId}`, async () => {
      const k = await unwrapKey({ kek: unb64u(x.kek), kekId: x.kekId, userId: x.userId, wrappedKeyId: x.wrappedKeyId, stored: x.stored });
      if (!equalBytes(k, unb64u(x.key))) throw new Error('key mismatch');
      const again = await wrapKey({ kek: unb64u(x.kek), kekId: x.kekId, userId: x.userId, wrappedKeyId: x.wrappedKeyId, key: k, iv: unb64u(x.iv) });
      if (again !== x.stored) throw new Error('re-wrap mismatch');
    });
  }
  for (const [i, x] of v.seal.entries()) {
    await run(`seal[${i}] ${x.sealedBy} ${x.suite}`, async (used) => {
      const seed = unb64u(x.recipientSeed);
      if (!equalBytes(kemPublicFromSeed(seed), unb64u(x.recipientPublic))) throw new Error('recipientPublic does not match seed');
      const pt = await open({ envelope: x.envelope, recipientSeed: seed, keyId: x.keyId, extraAad: unb64u(x.extraAad) }, b, used);
      if (fromUtf8(pt) !== x.plaintext) throw new Error('plaintext mismatch');
    });
  }
  return res;
}
