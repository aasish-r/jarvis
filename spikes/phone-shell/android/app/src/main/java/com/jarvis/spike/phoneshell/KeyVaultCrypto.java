package com.jarvis.spike.phoneshell;

import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.AlgorithmParameters;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;
import java.security.spec.ECParameterSpec;
import java.security.spec.ECPoint;
import java.security.spec.ECPublicKeySpec;
import java.util.Arrays;
import java.util.Base64;
import javax.crypto.Cipher;
import javax.crypto.KeyAgreement;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * Native half of the AMK hand-off into the WebView (T13 spike, #623). Pure JVM so it is unit-tested
 * against app/test/handoff-vector.ts, the same vector the page's WebCrypto code opens.
 *
 * kek = HKDF-SHA256(ECDH(nativeEph, pagePub), salt = "jarvis-handoff-v1",
 *                   info = "amk-handoff|" + b64u(pagePub) + "|" + b64u(nativePub))
 * ct  = AES-256-GCM(kek, iv, amk, aad = "jarvis-handoff-v1|" + userId + "|amk:amk:1")
 */
public final class KeyVaultCrypto {
    private KeyVaultCrypto() {}

    static final byte[] SALT = "jarvis-handoff-v1".getBytes(StandardCharsets.UTF_8);

    public static final class Sealed {
        public final byte[] nativePublic;
        public final byte[] iv;
        public final byte[] ct;

        Sealed(byte[] nativePublic, byte[] iv, byte[] ct) {
            this.nativePublic = nativePublic;
            this.iv = iv;
            this.ct = ct;
        }
    }

    public static String b64u(byte[] b) {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(b);
    }

    public static byte[] b64uDecode(String s) {
        return Base64.getUrlDecoder().decode(s);
    }

    /** RFC 5869 HKDF-SHA256, output up to 32 bytes (one block). */
    static byte[] hkdfSha256(byte[] ikm, byte[] salt, byte[] info, int len) throws GeneralSecurityException {
        if (len > 32) throw new IllegalArgumentException("len");
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(salt.length == 0 ? new byte[32] : salt, "HmacSHA256"));
        byte[] prk = mac.doFinal(ikm);
        mac.init(new SecretKeySpec(prk, "HmacSHA256"));
        mac.update(info);
        mac.update((byte) 1);
        byte[] t = mac.doFinal();
        Arrays.fill(prk, (byte) 0);
        byte[] out = Arrays.copyOf(t, len);
        Arrays.fill(t, (byte) 0);
        return out;
    }

    static ECParameterSpec p256() throws GeneralSecurityException {
        AlgorithmParameters p = AlgorithmParameters.getInstance("EC");
        p.init(new ECGenParameterSpec("secp256r1"));
        return p.getParameterSpec(ECParameterSpec.class);
    }

    /** Uncompressed 65-byte P-256 point (WebCrypto "raw") to a public key. */
    static ECPublicKey p256FromRaw(byte[] raw) throws GeneralSecurityException {
        if (raw.length != 65 || raw[0] != 4) throw new GeneralSecurityException("bad-public-key");
        BigInteger x = new BigInteger(1, Arrays.copyOfRange(raw, 1, 33));
        BigInteger y = new BigInteger(1, Arrays.copyOfRange(raw, 33, 65));
        return (ECPublicKey) KeyFactory.getInstance("EC").generatePublic(new ECPublicKeySpec(new ECPoint(x, y), p256()));
    }

    static byte[] rawFromP256(ECPublicKey pub) {
        byte[] out = new byte[65];
        out[0] = 4;
        put32(out, 1, pub.getW().getAffineX());
        put32(out, 33, pub.getW().getAffineY());
        return out;
    }

    private static void put32(byte[] out, int off, BigInteger v) {
        byte[] b = v.toByteArray(); // may carry a sign byte or be short
        int n = Math.min(b.length, 32);
        System.arraycopy(b, b.length - n, out, off + 32 - n, n);
    }

    /** Encrypt the AMK to the page's ephemeral key. Zeroes the shared secret and the KEK. */
    public static Sealed seal(byte[] amk, byte[] pagePublicRaw, KeyPair nativeEphemeral, byte[] iv, String userId)
            throws GeneralSecurityException {
        ECPublicKey page = p256FromRaw(pagePublicRaw);
        byte[] nativeRaw = rawFromP256((ECPublicKey) nativeEphemeral.getPublic());
        KeyAgreement ka = KeyAgreement.getInstance("ECDH");
        ka.init(nativeEphemeral.getPrivate());
        ka.doPhase(page, true);
        byte[] z = ka.generateSecret();
        byte[] info = ("amk-handoff|" + b64u(pagePublicRaw) + "|" + b64u(nativeRaw)).getBytes(StandardCharsets.UTF_8);
        byte[] kek = hkdfSha256(z, SALT, info, 32);
        Arrays.fill(z, (byte) 0);
        try {
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(kek, "AES"), new GCMParameterSpec(128, iv));
            c.updateAAD(("jarvis-handoff-v1|" + userId + "|amk:amk:1").getBytes(StandardCharsets.UTF_8));
            return new Sealed(nativeRaw, iv, c.doFinal(amk));
        } finally {
            Arrays.fill(kek, (byte) 0);
        }
    }
}
