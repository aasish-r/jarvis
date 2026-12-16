package com.jarvis.spike.phoneshell;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyInfo;
import android.security.keystore.KeyProperties;
import android.security.keystore.StrongBoxUnavailableException;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.SecureRandom;
import java.security.spec.ECGenParameterSpec;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.GCMParameterSpec;

/**
 * T13 spike (#623): keeps the account master key (AMK) wrapped by an Android Keystore AES-256-GCM key
 * (StrongBox when the device has it, no user-auth gate) and hands it to the WebView at app start through
 * an ECDH hand-off, so the page gets a non-extractable CryptoKey and the AMK bytes are never a JS value.
 * Logs and results carry timings and flags only, never key material.
 */
@CapacitorPlugin(name = "KeyVault")
public class KeyVaultPlugin extends Plugin {
    private static final String ALIAS = "jarvis-spike-amk-wrap";
    private static final String PREFS = "jarvis-keyvault";

    private SharedPreferences prefs() {
        return getContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private static byte[] wrapAad(String userId) {
        return ("jarvis-device-wrap-v1|" + userId + "|amk:amk:1").getBytes(StandardCharsets.UTF_8);
    }

    private static KeyStore keyStore() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        return ks;
    }

    private SecretKey generate(boolean strongBox) throws Exception {
        KeyGenParameterSpec.Builder b = new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .setUserAuthenticationRequired(false);
        if (strongBox && Build.VERSION.SDK_INT >= 28) b.setIsStrongBoxBacked(true);
        KeyGenerator kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        kg.init(b.build());
        return kg.generateKey();
    }

    private static String securityLevel(SecretKey key) {
        try {
            KeyInfo info = (KeyInfo) SecretKeyFactory.getInstance(key.getAlgorithm(), "AndroidKeyStore").getKeySpec(key, KeyInfo.class);
            if (Build.VERSION.SDK_INT >= 31) {
                switch (info.getSecurityLevel()) {
                    case KeyProperties.SECURITY_LEVEL_STRONGBOX:
                        return "strongbox";
                    case KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT:
                        return "tee";
                    case KeyProperties.SECURITY_LEVEL_SOFTWARE:
                        return "software";
                    default:
                        return "unknown";
                }
            }
            return info.isInsideSecureHardware() ? "secure-hardware" : "software";
        } catch (Exception e) {
            return "unknown";
        }
    }

    @PluginMethod
    public void status(PluginCall call) {
        try {
            JSObject r = new JSObject();
            r.put("hasKey", keyStore().containsAlias(ALIAS) && prefs().contains("amk"));
            r.put("strongBox", prefs().getBoolean("strongBox", false));
            r.put("securityLevel", prefs().getString("securityLevel", "none"));
            call.resolve(r);
        } catch (Exception e) {
            call.reject("status-failed");
        }
    }

    /** First run only: wrap the AMK under a fresh Keystore key. Phase 1 gets the AMK from the passkey PRF. */
    @PluginMethod
    public void provision(PluginCall call) {
        long t0 = System.nanoTime();
        String userId = call.getString("userId", "");
        byte[] amk = null;
        try {
            amk = KeyVaultCrypto.b64uDecode(call.getString("amk", ""));
            if (amk.length != 32) throw new IllegalArgumentException("bad-length");
            keyStore().deleteEntry(ALIAS);
            SecretKey key;
            boolean strongBox = true;
            try {
                key = generate(true);
            } catch (StrongBoxUnavailableException e) {
                strongBox = false;
                key = generate(false);
            }
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, key); // Keystore picks the IV
            c.updateAAD(wrapAad(userId));
            byte[] ct = c.doFinal(amk);
            String level = securityLevel(key);
            prefs().edit()
                .putString("amk", KeyVaultCrypto.b64u(c.getIV()) + "." + KeyVaultCrypto.b64u(ct))
                .putString("userId", userId)
                .putBoolean("strongBox", strongBox)
                .putString("securityLevel", level)
                .apply();
            JSObject r = new JSObject();
            r.put("strongBox", strongBox);
            r.put("securityLevel", level);
            r.put("ms", (System.nanoTime() - t0) / 1e6);
            call.resolve(r);
        } catch (Exception e) {
            call.reject("provision-failed: " + e.getClass().getSimpleName());
        } finally {
            if (amk != null) Arrays.fill(amk, (byte) 0);
        }
    }

    /** Unwrap the AMK with Keystore and re-encrypt it to the page's ephemeral ECDH key. */
    @PluginMethod
    public void handoff(PluginCall call) {
        long t0 = System.nanoTime();
        String userId = call.getString("userId", "");
        byte[] amk = null;
        try {
            if (!userId.equals(prefs().getString("userId", null))) throw new IllegalStateException("user-mismatch");
            String[] stored = prefs().getString("amk", "").split("\\.");
            if (stored.length != 2) throw new IllegalStateException("no-key");
            SecretKey key = (SecretKey) keyStore().getKey(ALIAS, null);
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, KeyVaultCrypto.b64uDecode(stored[0])));
            c.updateAAD(wrapAad(userId));
            amk = c.doFinal(KeyVaultCrypto.b64uDecode(stored[1]));
            long t1 = System.nanoTime();

            KeyPairGenerator kpg = KeyPairGenerator.getInstance("EC");
            kpg.initialize(new ECGenParameterSpec("secp256r1"));
            KeyPair eph = kpg.generateKeyPair();
            byte[] iv = new byte[12];
            new SecureRandom().nextBytes(iv);
            KeyVaultCrypto.Sealed s = KeyVaultCrypto.seal(amk, KeyVaultCrypto.b64uDecode(call.getString("publicKey", "")), eph, iv, userId);
            JSObject r = new JSObject();
            r.put("publicKey", KeyVaultCrypto.b64u(s.nativePublic));
            r.put("iv", KeyVaultCrypto.b64u(s.iv));
            r.put("ct", KeyVaultCrypto.b64u(s.ct));
            r.put("strongBox", prefs().getBoolean("strongBox", false));
            r.put("keystoreMs", (t1 - t0) / 1e6);
            r.put("ms", (System.nanoTime() - t0) / 1e6);
            call.resolve(r);
        } catch (Exception e) {
            call.reject("handoff-failed: " + e.getClass().getSimpleName());
        } finally {
            if (amk != null) Arrays.fill(amk, (byte) 0);
        }
    }

    /** Intent extras from `adb shell am start`: --ez bench true [--ez reset false] [--es proxy URL --es token T]. */
    @PluginMethod
    public void launchArgs(PluginCall call) {
        Intent i = getActivity().getIntent();
        JSObject r = new JSObject();
        r.put("bench", i != null && i.getBooleanExtra("bench", false));
        r.put("reset", i == null || i.getBooleanExtra("reset", true));
        if (i != null && i.getStringExtra("proxy") != null) r.put("proxy", i.getStringExtra("proxy"));
        if (i != null && i.getStringExtra("token") != null) r.put("token", i.getStringExtra("token"));
        call.resolve(r);
    }

    /** Bench results (numbers only) to files/t13-result.json, for `adb shell run-as ... cat`. */
    @PluginMethod
    public void saveResult(PluginCall call) {
        File f = new File(getContext().getFilesDir(), "t13-result.json");
        try (FileOutputStream out = new FileOutputStream(f)) {
            out.write(call.getString("json", "{}").getBytes(StandardCharsets.UTF_8));
            JSObject r = new JSObject();
            r.put("path", f.getAbsolutePath());
            call.resolve(r);
        } catch (Exception e) {
            call.reject("save-failed");
        }
    }

    @PluginMethod
    public void reset(PluginCall call) {
        try {
            keyStore().deleteEntry(ALIAS);
            prefs().edit().clear().apply();
            call.resolve();
        } catch (Exception e) {
            call.reject("reset-failed");
        }
    }
}
