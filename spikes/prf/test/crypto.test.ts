// Checks src/crypto.ts against spikes/contracts/crypto.md §1, using node:crypto as an independent oracle.
import { createCipheriv, createHash, createHmac, hkdfSync, randomBytes } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  AMK_KEY_ID,
  FINGERPRINT_MESSAGE,
  PRF_KEK_ID,
  amkFingerprint,
  amkFingerprintFromBytes,
  b64u,
  deriveKek,
  deriveKekBytes,
  fromB64u,
  generateAmkForWrapping,
  parseWrapped,
  prfFingerprint,
  prfSalt,
  unwrapAmk,
  unwrapRaw,
  wrapCryptoKey,
  wrapRaw,
} from "../src/crypto.ts";

const u8 = (b: Buffer) => new Uint8Array(b);
const prf = u8(Buffer.alloc(32, 0x11));
const credId = u8(Buffer.from("00112233445566778899aabbccddeeff", "hex"));
const ctx = { userId: "u_spike_1", wrappedKeyId: AMK_KEY_ID, kekId: PRF_KEK_ID };

/** Oracle for crypto.md "Wrapping a key", independent of Web Crypto. */
function oracleWrap(kek: Uint8Array, key: Uint8Array, iv: Uint8Array, c: typeof ctx): string {
  const cipher = createCipheriv("aes-256-gcm", kek, iv);
  cipher.setAAD(Buffer.from(`jarvis-wrap-v1|${c.userId}|${c.wrappedKeyId}|${c.kekId}`, "utf8"));
  const ct = Buffer.concat([cipher.update(key), cipher.final(), cipher.getAuthTag()]);
  return `w1.${c.kekId}.${b64u(iv)}.${b64u(ct)}`;
}

describe("encodings", () => {
  it("b64u is base64url without padding and round-trips", () => {
    for (let n = 0; n < 40; n++) {
      const b = u8(randomBytes(n));
      const s = b64u(b);
      expect(s).toBe(Buffer.from(b).toString("base64url"));
      expect(s).not.toMatch(/[=+/]/);
      expect(fromB64u(s)).toEqual(b);
    }
  });
});

describe("PRF salt and KEK (crypto.md §1, KEK from a passkey)", () => {
  it("PRF eval input is SHA-256(utf8('jarvis-prf-v1'))", async () => {
    const expected = createHash("sha256").update("jarvis-prf-v1", "utf8").digest();
    expect(await prfSalt()).toEqual(u8(expected));
  });

  it("KEK = HKDF-SHA-256(PRF, salt 'jarvis-prf-kek', info 'amk-wrap|' + b64u(credId)), 256 bits", async () => {
    const expected = hkdfSync("sha256", prf, "jarvis-prf-kek", `amk-wrap|${b64u(credId)}`, 32);
    expect(await deriveKekBytes(prf, credId)).toEqual(new Uint8Array(expected));
  });

  it("the KEK is bound to the credential id", async () => {
    const other = await deriveKekBytes(prf, u8(Buffer.from("ff", "hex")));
    expect(other).not.toEqual(await deriveKekBytes(prf, credId));
  });

  it("the derived KEK CryptoKey is non-extractable", async () => {
    const kek = await deriveKek(prf, credId);
    expect(kek.extractable).toBe(false);
    await expect(crypto.subtle.exportKey("raw", kek)).rejects.toThrow();
  });
});

describe("wrapping (crypto.md §1, Wrapping a key)", () => {
  it("matches the independent AES-256-GCM oracle byte for byte with a fixed IV", async () => {
    const kekBytes = await deriveKekBytes(prf, credId);
    const amk = u8(Buffer.alloc(32, 0xa5));
    const iv = u8(Buffer.alloc(12, 0x07));
    const ours = await wrapRaw(await deriveKek(prf, credId), amk, ctx, iv);
    expect(ours).toBe(oracleWrap(kekBytes, amk, iv, ctx));
    expect(ours.startsWith("w1.prf:amk:1.")).toBe(true);
    // 32-byte key + 16-byte tag
    expect(parseWrapped(ours).ct.length).toBe(48);
  });

  it("wrapCryptoKey → unwrapAmk gives non-extractable keys with the right fingerprint", async () => {
    const kek = await deriveKek(prf, credId);
    const amk = await generateAmkForWrapping();
    const raw = new Uint8Array(await crypto.subtle.exportKey("raw", amk));
    const stored = await wrapCryptoKey(kek, amk, ctx);
    expect(await unwrapRaw(kek, stored, ctx)).toEqual(raw);

    const keys = await unwrapAmk(kek, stored, ctx);
    expect(keys.aes.extractable).toBe(false);
    expect(keys.hmac.extractable).toBe(false);
    await expect(crypto.subtle.exportKey("raw", keys.aes)).rejects.toThrow();

    const mac = createHmac("sha256", raw).update(FINGERPRINT_MESSAGE, "utf8").digest();
    const expected = createHash("sha256").update(mac).digest().subarray(0, 8).toString("hex");
    expect(await amkFingerprint(keys.hmac)).toBe(expected);
    expect(await amkFingerprintFromBytes(raw)).toBe(expected);
  });

  it("a fresh IV is used on every wrap", async () => {
    const kek = await deriveKek(prf, credId);
    const amk = await generateAmkForWrapping();
    const a = parseWrapped(await wrapCryptoKey(kek, amk, ctx)).iv;
    const b = parseWrapped(await wrapCryptoKey(kek, amk, ctx)).iv;
    expect(b64u(a)).not.toBe(b64u(b));
  });

  it("fails closed on wrong user, key id, KEK id, credential or tampering", async () => {
    const kek = await deriveKek(prf, credId);
    const stored = await wrapRaw(kek, u8(randomBytes(32)), ctx);
    await expect(unwrapRaw(kek, stored, { ...ctx, userId: "u_other" })).rejects.toThrow();
    await expect(unwrapRaw(kek, stored, { ...ctx, wrappedKeyId: "amk:amk:2" })).rejects.toThrow();
    await expect(unwrapRaw(kek, stored, { ...ctx, kekId: "recovery:amk:1" })).rejects.toThrow("kek_id_mismatch");
    const otherCred = await deriveKek(prf, u8(Buffer.from("01", "hex")));
    await expect(unwrapAmk(otherCred, stored, ctx)).rejects.toThrow();
    const otherPrf = await deriveKek(u8(Buffer.alloc(32, 0x12)), credId);
    await expect(unwrapAmk(otherPrf, stored, ctx)).rejects.toThrow();
    const p = parseWrapped(stored);
    p.ct[0] ^= 1;
    await expect(unwrapRaw(kek, `w1.${p.kekId}.${b64u(p.iv)}.${b64u(p.ct)}`, ctx)).rejects.toThrow();
    expect(() => parseWrapped("w2.prf:amk:1.a.b")).toThrow("bad_wrapped_format");
  });
});

describe("fingerprints", () => {
  it("PRF fingerprint is the first 8 bytes of SHA-256(PRF output)", async () => {
    const expected = createHash("sha256").update(prf).digest().subarray(0, 8).toString("hex");
    expect(await prfFingerprint(prf)).toBe(expected);
    expect(expected).toHaveLength(16);
  });
});

// Shared vectors from T3, when they exist on this branch (crypto.md §4 `wrap.json`).
const vectorsPath = new URL("../../contracts/vectors/wrap.json", import.meta.url);
describe.skipIf(!existsSync(vectorsPath))("contracts/vectors/wrap.json", () => {
  it("every vector wraps and unwraps exactly", async () => {
    type V = { kek: string; kekId: string; userId: string; wrappedKeyId: string; iv: string; key: string; stored: string };
    const vectors = JSON.parse(readFileSync(vectorsPath, "utf8")) as V[];
    for (const v of vectors) {
      const kek = await crypto.subtle.importKey("raw", fromB64u(v.kek), "AES-GCM", false, ["encrypt", "decrypt"]);
      const c = { userId: v.userId, wrappedKeyId: v.wrappedKeyId, kekId: v.kekId };
      expect(await wrapRaw(kek, fromB64u(v.key), c, fromB64u(v.iv))).toBe(v.stored);
      expect(b64u(await unwrapRaw(kek, v.stored, c))).toBe(v.key);
    }
  });
});
