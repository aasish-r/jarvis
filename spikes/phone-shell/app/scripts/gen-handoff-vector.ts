// One-off: writes test/handoff-vector.ts, a fixed native->WebView key hand-off produced with node:crypto
// (an implementation independent of the page's WebCrypto code). The page test (test/handoff.test.ts) opens
// it with WebCrypto; the Android JVM test (KeyVaultCryptoTest) must produce the same ciphertext. All keys
// here are throwaway test keys, generated for this file only.
import { createCipheriv, createECDH, createPrivateKey, hkdfSync, randomBytes } from "node:crypto";
import { writeFileSync } from "node:fs";
import { encryptField, handoffAad, handoffInfo, HANDOFF_SALT, b64uEncode, rkKeyId, wrapW1 } from "../src/fieldcrypto.ts";

const userId = "u_spike_meera";
const b = (x: Uint8Array) => b64uEncode(new Uint8Array(x));
const page = createECDH("prime256v1");
page.generateKeys();
const native = createECDH("prime256v1");
native.generateKeys();
const pagePub = new Uint8Array(page.getPublicKey());
const nativePub = new Uint8Array(native.getPublicKey());
// PKCS#8 for the page private key (WebCrypto imports pkcs8) and the raw native private scalar (Java test).
const jwk = (e: ReturnType<typeof createECDH>) => {
  const pub = e.getPublicKey();
  return { kty: "EC", crv: "P-256", x: b(pub.subarray(1, 33)), y: b(pub.subarray(33, 65)), d: b(e.getPrivateKey()) };
};
const pagePkcs8 = createPrivateKey({ key: jwk(page), format: "jwk" }).export({ type: "pkcs8", format: "der" });
const nativePkcs8 = createPrivateKey({ key: jwk(native), format: "jwk" }).export({ type: "pkcs8", format: "der" });

const z = native.computeSecret(page.getPublicKey());
const kek = Buffer.from(hkdfSync("sha256", z, HANDOFF_SALT, handoffInfo(pagePub, nativePub), 32));
const amk = randomBytes(32);
const iv = randomBytes(12);
const c = createCipheriv("aes-256-gcm", kek, iv);
c.setAAD(handoffAad(userId));
const ct = Buffer.concat([c.update(amk), c.final(), c.getAuthTag()]);

// A check value: a test key wrapped by the AMK, and a field under that key.
const amkKey = await crypto.subtle.importKey("raw", amk, "AES-GCM", false, ["wrapKey"]);
const testKey = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, true, ["encrypt", "decrypt"]);
const checkWrapped = await wrapW1(amkKey, "amk:amk:1", userId, "dek:tasks:1", testKey);
const checkField = await encryptField(testKey, rkKeyId("tasks", "t_check"), "tasks", "t_check", "title", "handoff-ok");

const vector = {
  userId,
  pagePkcs8: b(pagePkcs8),
  pagePub: b(pagePub),
  nativePkcs8: b(nativePkcs8),
  nativePub: b(nativePub),
  amk: b(amk),
  iv: b(iv),
  ct: b(ct),
  checkWrapped,
  checkField,
};
// A .ts module (not JSON) so every line can carry the detect-secrets allowlist pragma.
writeFileSync(
  new URL("../test/handoff-vector.ts", import.meta.url),
  [
    "// Throwaway test keys for the T13 native->WebView hand-off vector (written by app/scripts/gen-handoff-vector.ts).",
    "// Not real key material. Read by test/handoff.test.ts and by the Android JVM test KeyVaultCryptoTest.",
    "export default {",
    ...Object.entries(vector).map(([k, v]) => `  ${k}: "${v}", // pragma: allowlist secret`),
    "};",
    "",
  ].join("\n"),
);
console.log("handoff vector written");
