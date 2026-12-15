// crypto.md §2: field encryption at rest.
import { b64u, fromUtf8, unb64u, utf8 } from './b64u.ts';
import { aesGcm } from './primitives.ts';
import { checkKeyId } from './wrap.ts';

export const fieldAad = (table: string, rowId: string, column: string, keyId: string) =>
  utf8('jarvis-field-v1|' + table + '|' + rowId + '|' + column + '|' + keyId);

export interface FieldLoc { table: string; rowId: string; column: string }

export async function encryptField(i: FieldLoc & { dek: Uint8Array | CryptoKey; keyId: string; plaintext: string; iv?: Uint8Array }): Promise<string> {
  checkKeyId(i.keyId);
  const iv = i.iv ?? crypto.getRandomValues(new Uint8Array(12));
  const ct = await aesGcm('enc', i.dek, iv, utf8(i.plaintext), fieldAad(i.table, i.rowId, i.column, i.keyId));
  return 'f1.' + i.keyId + '.' + b64u(iv) + '.' + b64u(ct);
}

/** Returns the keyId a stored field claims, so the caller can pick the DEK. */
export function fieldKeyId(stored: string): string {
  const p = stored.split('.');
  if (p.length !== 4 || p[0] !== 'f1') throw new Error('bad field format');
  return checkKeyId(p[1]!);
}

export async function decryptField(i: FieldLoc & { dek: Uint8Array | CryptoKey; stored: string }): Promise<string> {
  const keyId = fieldKeyId(i.stored);
  const p = i.stored.split('.');
  const iv = unb64u(p[2]!);
  if (iv.length !== 12) throw new Error('bad iv length');
  return fromUtf8(await aesGcm('dec', i.dek, iv, unb64u(p[3]!), fieldAad(i.table, i.rowId, i.column, keyId)));
}
