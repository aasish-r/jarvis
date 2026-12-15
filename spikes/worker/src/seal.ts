// T12: sealed envelope to the user's public key, exactly as spikes/contracts/crypto.md §3, used to
// seal the fresh record key (RK) of every record the server creates while running a job.
// Native WebCrypto only (X-Wing via `webcrypto_modern_algorithms`, HKDF-SHA-384, AES-256-GCM): if the
// runtime lacks the KEM this fails closed; there is no classical-only path.
//
// Stored form (crypto.md §1 names the `s1.` prefix but does not spell it out; this is the spike's
// choice): "s1." + h + "." + c + "." + iv + "." + ct, i.e. the §3 wire JSON fields in order. All four
// are b64u, so "." is a safe separator.
import { b64uDecode, b64uEncode, CryptoError } from "./crypto";

export const SEAL_SUITE = "mlkem768-x25519-hkdf-sha384-aes256gcm";
const SUITES = ["mlkem768-x25519-hkdf-sha384-chacha20poly1305", SEAL_SUITE] as const;
type Suite = (typeof SUITES)[number];
const KEM = "MLKEM768-X25519";
export const KEM_PUBLIC_LEN = 1216;
const KEM_SEED_LEN = 32;
const KEM_CAPSULE_LEN = 1120;
const SEAL_KEY_ID = /^seal:[a-z]+:[0-9]+$/;

const enc = new TextEncoder();
const dec = new TextDecoder("utf-8", { fatal: true, ignoreBOM: false });
// WebCrypto "Modern Algorithms" methods (encapsulateBits, raw-seed, ChaCha20-Poly1305) are not typed yet.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const subtle = (): any => crypto.subtle;

export interface SealingKey {
  keyId: string; // recipient keyId, e.g. "seal:amk:1"
  publicKey: string; // b64u raw-public, 1216 bytes
}

export function checkSealingKey(v: unknown): SealingKey {
  const k = v as Partial<SealingKey> | null;
  if (!k || typeof k.keyId !== "string" || !SEAL_KEY_ID.test(k.keyId)) throw new CryptoError("bad-seal-key-id");
  if (typeof k.publicKey !== "string" || b64uDecode(k.publicKey).length !== KEM_PUBLIC_LEN)
    throw new CryptoError("bad-seal-public-key");
  return { keyId: k.keyId, publicKey: k.publicKey };
}

/** extraAad for sealing a record key: binds the envelope to the user and the RK's wrappedKeyId. */
export function rkSealAad(userId: string, wrappedKeyId: string): Uint8Array {
  return enc.encode(`jarvis-seal-v1|${userId}|${wrappedKeyId}`);
}

function len32(n: number): Uint8Array {
  const b = new Uint8Array(4);
  new DataView(b.buffer).setUint32(0, n);
  return b;
}
function concat(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) {
    out.set(p, o);
    o += p.length;
  }
  return out;
}
const sealAad = (h: Uint8Array, c: Uint8Array, extra: Uint8Array) => concat(len32(h.length), h, len32(c.length), c, extra);

async function hkdf384(ikm: Uint8Array, info: Uint8Array): Promise<Uint8Array> {
  const k = await subtle().importKey("raw", ikm, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await subtle().deriveBits({ name: "HKDF", hash: "SHA-384", salt: new Uint8Array(0), info }, k, 256));
}

async function aead(dir: "enc" | "dec", suite: Suite, rawKey: Uint8Array, iv: Uint8Array, data: Uint8Array, aad: Uint8Array) {
  const isChacha = suite !== SEAL_SUITE;
  const k = isChacha
    ? await subtle().importKey("raw-secret", rawKey, { name: "ChaCha20-Poly1305" }, false, ["encrypt", "decrypt"])
    : await subtle().importKey("raw", rawKey, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
  const alg = isChacha
    ? { name: "ChaCha20-Poly1305", iv, additionalData: aad }
    : { name: "AES-GCM", iv, additionalData: aad, tagLength: 128 };
  return new Uint8Array(dir === "enc" ? await subtle().encrypt(alg, k, data) : await subtle().decrypt(alg, k, data));
}

/** Seal `plaintext` to the recipient (crypto.md §3) and return the `s1.` string. */
export async function sealToUser(recipient: SealingKey, plaintext: Uint8Array, extraAad: Uint8Array): Promise<string> {
  if (typeof subtle().encapsulateBits !== "function") throw new CryptoError("no-native-kem"); // fail closed
  const header = enc.encode(JSON.stringify({ version: 1, suite: SEAL_SUITE, keyId: recipient.keyId }));
  const pub = await subtle().importKey("raw-public", b64uDecode(recipient.publicKey), { name: KEM }, false, ["encapsulateBits"]);
  const e = await subtle().encapsulateBits({ name: KEM }, pub);
  const ss = new Uint8Array(e.sharedKey);
  const capsule = new Uint8Array(e.ciphertext);
  const aad = sealAad(header, capsule, extraAad);
  const key = await hkdf384(ss, aad);
  ss.fill(0);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  try {
    const ct = await aead("enc", SEAL_SUITE, key, iv, plaintext, aad);
    return `s1.${b64uEncode(header)}.${b64uEncode(capsule)}.${b64uEncode(iv)}.${b64uEncode(ct)}`;
  } finally {
    key.fill(0);
  }
}

/** Open an `s1.` string with the recipient's raw-seed private key. Device side; any mismatch throws. */
export async function openSealed(stored: string, seed: Uint8Array, keyId: string, extraAad: Uint8Array): Promise<Uint8Array> {
  const p = stored.split(".");
  if (p.length !== 5 || p[0] !== "s1") throw new CryptoError("bad-sealed");
  const header = b64uDecode(p[1]!);
  const capsule = b64uDecode(p[2]!);
  const iv = b64uDecode(p[3]!);
  const h = JSON.parse(dec.decode(header)) as Record<string, unknown>;
  if (Object.keys(h).sort().join(",") !== "keyId,suite,version" || h.version !== 1) throw new CryptoError("bad-seal-header");
  if (!(SUITES as readonly unknown[]).includes(h.suite)) throw new CryptoError("seal-suite-not-allowed");
  if (h.keyId !== keyId) throw new CryptoError("seal-key-id-mismatch");
  if (seed.length !== KEM_SEED_LEN || capsule.length !== KEM_CAPSULE_LEN || iv.length !== 12) throw new CryptoError("bad-sealed");
  const priv = await subtle().importKey("raw-seed", seed, { name: KEM }, false, ["decapsulateBits"]);
  const ss = new Uint8Array(await subtle().decapsulateBits({ name: KEM }, priv, capsule));
  const aad = sealAad(header, capsule, extraAad);
  const key = await hkdf384(ss, aad);
  ss.fill(0);
  try {
    return await aead("dec", h.suite as Suite, key, iv, b64uDecode(p[4]!), aad);
  } catch {
    throw new CryptoError("open-failed");
  } finally {
    key.fill(0);
  }
}
