// Native -> WebView key hand-off: the page opens a reply produced by an independent implementation
// (node:crypto, the same bytes the Android KeyVaultCrypto JVM test must reproduce).
import { describe, expect, it } from "vitest";
import { b64uDecode, decryptField, openHandoff, rkKeyId, unwrapW1 } from "../src/fieldcrypto.ts";
import v from "./handoff-vector.ts";

describe("key hand-off", () => {
  it("opens the native reply into a non-extractable AMK that unwraps keys", async () => {
    const priv = await crypto.subtle.importKey("pkcs8", b64uDecode(v.pagePkcs8), { name: "ECDH", namedCurve: "P-256" }, false, ["deriveBits"]);
    const amk = await openHandoff(priv, b64uDecode(v.pagePub), { publicKey: v.nativePub, iv: v.iv, ct: v.ct }, v.userId);
    expect(amk.extractable).toBe(false);
    expect([...amk.usages].sort()).toEqual(["unwrapKey", "wrapKey"]);
    const k = await unwrapW1(amk, "amk:amk:1", v.userId, "dek:tasks:1", v.checkWrapped, ["decrypt"]);
    expect(await decryptField(k, rkKeyId("tasks", "t_check"), "tasks", "t_check", "title", v.checkField)).toBe("handoff-ok");
  });

  it("refuses a reply bound to another user", async () => {
    const priv = await crypto.subtle.importKey("pkcs8", b64uDecode(v.pagePkcs8), { name: "ECDH", namedCurve: "P-256" }, false, ["deriveBits"]);
    await expect(openHandoff(priv, b64uDecode(v.pagePub), { publicKey: v.nativePub, iv: v.iv, ct: v.ct }, "u_other")).rejects.toThrow();
  });
});
