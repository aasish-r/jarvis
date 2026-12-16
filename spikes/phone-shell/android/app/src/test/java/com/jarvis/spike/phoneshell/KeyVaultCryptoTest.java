package com.jarvis.spike.phoneshell;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.PrivateKey;
import java.security.spec.PKCS8EncodedKeySpec;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.Test;

/** The native hand-off must produce exactly the bytes in app/test/handoff-vector.ts (opened by WebCrypto). */
public class KeyVaultCryptoTest {
    private static String field(String json, String name) {
        Matcher m = Pattern.compile("\\b" + name + "\\s*:\\s*\"([^\"]*)\"").matcher(json);
        if (!m.find()) throw new AssertionError("missing " + name);
        return m.group(1);
    }

    private static byte[] hex(String s) {
        byte[] out = new byte[s.length() / 2];
        for (int i = 0; i < out.length; i++) out[i] = (byte) Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return out;
    }

    @Test
    public void hkdfMatchesRfc5869Case1() throws Exception {
        byte[] okm = KeyVaultCrypto.hkdfSha256(hex("0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b"), hex("000102030405060708090a0b0c"), hex("f0f1f2f3f4f5f6f7f8f9"), 32);
        assertArrayEquals(hex("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf"), okm); // pragma: allowlist secret
    }

    @Test
    public void sealMatchesTheSharedVector() throws Exception {
        String json = new String(Files.readAllBytes(Paths.get("../../app/test/handoff-vector.ts")), StandardCharsets.UTF_8);
        PrivateKey priv = KeyFactory.getInstance("EC").generatePrivate(new PKCS8EncodedKeySpec(KeyVaultCrypto.b64uDecode(field(json, "nativePkcs8"))));
        byte[] nativePub = KeyVaultCrypto.b64uDecode(field(json, "nativePub"));
        KeyPair eph = new KeyPair(KeyVaultCrypto.p256FromRaw(nativePub), priv);
        assertArrayEquals(nativePub, KeyVaultCrypto.rawFromP256(KeyVaultCrypto.p256FromRaw(nativePub)));
        KeyVaultCrypto.Sealed s = KeyVaultCrypto.seal(
            KeyVaultCrypto.b64uDecode(field(json, "amk")),
            KeyVaultCrypto.b64uDecode(field(json, "pagePub")),
            eph,
            KeyVaultCrypto.b64uDecode(field(json, "iv")),
            field(json, "userId"));
        assertEquals(field(json, "ct"), KeyVaultCrypto.b64u(s.ct));
        assertArrayEquals(nativePub, s.nativePublic);
    }
}
