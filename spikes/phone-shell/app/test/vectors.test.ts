// The device crypto follows contracts/vectors exactly (field.json, wrap.json).
import { describe, expect, it } from "vitest";
import { b64uDecode, decryptField, encryptField, importRaw, unwrapW1, wrapW1 } from "../src/fieldcrypto.ts";
import field from "../../../contracts/vectors/field.json";
import wrap from "../../../contracts/vectors/wrap.json";

describe("contract vectors", () => {
  it("field.json: encrypt is byte-identical and decrypt round-trips", async () => {
    for (const v of field) {
      const key = await importRaw(b64uDecode(v.dek), ["encrypt", "decrypt"]);
      expect(await encryptField(key, v.keyId, v.table, v.rowId, v.column, v.plaintext, b64uDecode(v.iv))).toBe(v.stored);
      expect(await decryptField(key, v.keyId, v.table, v.rowId, v.column, v.stored)).toBe(v.plaintext);
      await expect(decryptField(key, v.keyId, v.table, "other_row", v.column, v.stored)).rejects.toThrow("decrypt-failed");
    }
  });

  it("wrap.json: wrapKey is byte-identical; unwrapKey gives a non-extractable key that opens field.json", async () => {
    for (const v of wrap) {
      const kek = await importRaw(b64uDecode(v.kek), ["wrapKey", "unwrapKey"]);
      const key = await importRaw(b64uDecode(v.key), ["encrypt"], true);
      expect(await wrapW1(kek, v.kekId, v.userId, v.wrappedKeyId, key, b64uDecode(v.iv))).toBe(v.stored);
      const unwrapped = await unwrapW1(kek, v.kekId, v.userId, v.wrappedKeyId, v.stored, ["decrypt"]);
      expect(unwrapped.extractable).toBe(false);
      await expect(unwrapW1(kek, v.kekId, "someone_else", v.wrappedKeyId, v.stored, ["decrypt"])).rejects.toThrow("unwrap-failed");
      const f = field.find((x) => x.dek === v.key);
      if (f) expect(await decryptField(unwrapped, f.keyId, f.table, f.rowId, f.column, f.stored)).toBe(f.plaintext);
    }
  });
});
