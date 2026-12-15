import { describe, expect, it } from 'vitest';
import {
  type Backends, SUITES, b64u, decryptField, encryptField, fromUtf8, kekFromPrf, kemPublicFromSeed, open, prfEvalInput, seal, unb64u, unwrapKey, utf8, wrapKey,
} from '../src/index.ts';

const rnd = (n: number) => crypto.getRandomValues(new Uint8Array(n));
const COMBOS: Array<[string, Backends]> = [
  ['auto', {}],
  ['noble', { kem: 'noble', chacha: 'noble', hkdf: 'noble' }],
  // hkdf stays 'auto': Node's WebCrypto caps HKDF info at 1024 bytes and the
  // contract's info (the whole AAD, ~1.2 KB) exceeds it, so Node uses noble HKDF.
  ['native', { kem: 'native', chacha: 'native', hkdf: 'auto' }],
];

describe('field encryption (§2)', () => {
  it('round-trips and binds table/row/column/keyId', async () => {
    const dek = rnd(32);
    const stored = await encryptField({ dek, keyId: 'dek:tasks:1', table: 'tasks', rowId: 't_1', column: 'title', plaintext: 'hello ☕' });
    expect(stored).toMatch(/^f1\.dek:tasks:1\.[A-Za-z0-9_-]{16}\.[A-Za-z0-9_-]+$/);
    expect(await decryptField({ dek, table: 'tasks', rowId: 't_1', column: 'title', stored })).toBe('hello ☕');
    await expect(decryptField({ dek, table: 'tasks', rowId: 't_2', column: 'title', stored })).rejects.toThrow();
    await expect(decryptField({ dek, table: 'tasks', rowId: 't_1', column: 'notes', stored })).rejects.toThrow();
    await expect(decryptField({ dek, table: 'tasks', rowId: 't_1', column: 'title', stored: stored.replace('dek:tasks:1', 'dek:tasks:2') })).rejects.toThrow();
    await expect(decryptField({ dek: rnd(32), table: 'tasks', rowId: 't_1', column: 'title', stored })).rejects.toThrow();
  });
  it('uses a fresh IV per write', async () => {
    const dek = rnd(32), a = { dek, keyId: 'dek:tasks:1', table: 't', rowId: 'r', column: 'c', plaintext: 'x' };
    expect(await encryptField(a)).not.toBe(await encryptField(a));
  });
});

describe('wrapping (§1)', () => {
  it('round-trips and binds userId/wrappedKeyId/kekId', async () => {
    const kek = rnd(32), key = rnd(32);
    const stored = await wrapKey({ kek, kekId: 'amk:amk:1', userId: 'u1', wrappedKeyId: 'dek:tasks:1', key });
    expect(stored.startsWith('w1.amk:amk:1.')).toBe(true);
    expect(await unwrapKey({ kek, kekId: 'amk:amk:1', userId: 'u1', wrappedKeyId: 'dek:tasks:1', stored })).toEqual(key);
    await expect(unwrapKey({ kek, kekId: 'amk:amk:1', userId: 'u2', wrappedKeyId: 'dek:tasks:1', stored })).rejects.toThrow();
    await expect(unwrapKey({ kek, kekId: 'amk:amk:1', userId: 'u1', wrappedKeyId: 'dek:journal:1', stored })).rejects.toThrow();
    await expect(unwrapKey({ kek, kekId: 'prf:amk:1', userId: 'u1', wrappedKeyId: 'dek:tasks:1', stored })).rejects.toThrow('kekId mismatch');
  });
  it('wraps the AMK under a non-extractable PRF-derived KEK', async () => {
    expect((await prfEvalInput()).length).toBe(32);
    const prf = rnd(32), cred = rnd(16), amk = rnd(32);
    const kek = await kekFromPrf(prf, cred);
    expect(kek.extractable).toBe(false);
    const stored = await wrapKey({ kek, kekId: 'prf:amk:1', userId: 'u1', wrappedKeyId: 'amk:amk:1', key: amk });
    expect(await unwrapKey({ kek: await kekFromPrf(prf, cred), kekId: 'prf:amk:1', userId: 'u1', wrappedKeyId: 'amk:amk:1', stored })).toEqual(amk);
    await expect(unwrapKey({ kek: await kekFromPrf(prf, rnd(16)), kekId: 'prf:amk:1', userId: 'u1', wrappedKeyId: 'amk:amk:1', stored })).rejects.toThrow();
  });
});

describe('sealed envelope (§3)', () => {
  const seed = rnd(32), pub = kemPublicFromSeed(seed), extraAad = utf8('jarvis-seal-v1|u1|test');
  const base = { recipientSeed: seed, keyId: 'seal:amk:1', extraAad };

  for (const suite of SUITES) for (const [sl, sb] of COMBOS) for (const [ol, ob] of COMBOS) {
    it(`${suite}: seal ${sl} -> open ${ol}`, async () => {
      const usedS = {}, usedO = {};
      const env = await seal({ suite, recipientPublic: pub, keyId: 'seal:amk:1', plaintext: utf8('pay Rohan ₹1,299'), extraAad }, sb, usedS);
      expect(unb64u(env.c).length).toBe(1120);
      expect(JSON.parse(fromUtf8(unb64u(env.h)))).toEqual({ version: 1, suite, keyId: 'seal:amk:1' });
      expect(fromUtf8(await open({ envelope: env, ...base }, ob, usedO))).toBe('pay Rohan ₹1,299');
    });
  }

  it('rejects tampering, wrong recipient, wrong extraAad', async () => {
    const env = await seal({ suite: SUITES[0], recipientPublic: pub, keyId: 'seal:amk:1', plaintext: utf8('x'), extraAad });
    const flip = (s: string) => { const b = unb64u(s); b[b.length - 1]! ^= 1; return b64u(b); };
    await expect(open({ ...base, envelope: { ...env, ct: flip(env.ct) } })).rejects.toThrow();
    await expect(open({ ...base, envelope: { ...env, c: flip(env.c) } })).rejects.toThrow();
    await expect(open({ ...base, envelope: { ...env, iv: flip(env.iv) } })).rejects.toThrow();
    await expect(open({ ...base, envelope: env, extraAad: utf8('jarvis-seal-v1|u2|test') })).rejects.toThrow();
    await expect(open({ ...base, envelope: env, recipientSeed: rnd(32) })).rejects.toThrow();
    await expect(open({ ...base, envelope: env, keyId: 'seal:amk:2' })).rejects.toThrow('keyId mismatch');
    await expect(open({ ...base, envelope: env, suites: [SUITES[1]] })).rejects.toThrow('suite not allowed');
  });

  it('never accepts or produces a classical-only or unknown suite (no silent downgrade)', async () => {
    const env = await seal({ suite: SUITES[1], recipientPublic: pub, keyId: 'seal:amk:1', plaintext: utf8('x'), extraAad });
    for (const h of [
      { version: 1, suite: 'x25519-hkdf-sha256-aes256gcm', keyId: 'seal:amk:1' },
      { version: 1, suite: 'mlkem768-hkdf-sha384-aes256gcm', keyId: 'seal:amk:1' },
      { version: 2, suite: SUITES[1], keyId: 'seal:amk:1' },
      { version: 1, suite: SUITES[1], keyId: 'seal:amk:1', kem: 'X25519' },
    ]) await expect(open({ ...base, envelope: { ...env, h: b64u(utf8(JSON.stringify(h))) } })).rejects.toThrow();
    // A header with the same fields but different bytes changes the AAD, so it fails too.
    const respaced = b64u(utf8(JSON.stringify({ version: 1, suite: SUITES[1], keyId: 'seal:amk:1' }, null, 1)));
    await expect(open({ ...base, envelope: { ...env, h: respaced } })).rejects.toThrow();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    await expect(seal({ suite: 'x25519-hkdf-sha256-aes256gcm' as any, recipientPublic: pub, keyId: 'seal:amk:1', plaintext: utf8('x'), extraAad })).rejects.toThrow('suite not allowed');
    // A classical X25519 public key (32 bytes) is refused outright.
    await expect(seal({ suite: SUITES[0], recipientPublic: rnd(32), keyId: 'seal:amk:1', plaintext: utf8('x'), extraAad })).rejects.toThrow();
  });
});
