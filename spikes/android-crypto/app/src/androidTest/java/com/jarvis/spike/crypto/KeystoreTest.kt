package com.jarvis.spike.crypto

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec

/**
 * Owner-approved design: an AndroidKeyStore AES-256-GCM key, StrongBox-backed, with NO user-auth
 * requirement, wraps the AMK/DEKs on the phone. Measures per-operation latency (StrongBox vs TEE).
 */
@RunWith(AndroidJUnit4::class)
class KeystoreTest {
    private val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun gen(alias: String, strongBox: Boolean): SecretKey {
        ks.deleteEntry(alias)
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256).setIsStrongBoxBacked(strongBox).build() // no setUserAuthenticationRequired
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply { init(spec) }.generateKey()
    }

    private fun stats(ns: List<Long>): JSONObject {
        val ms = ns.map { it / 1e6 }.sorted()
        fun q(p: Double) = ms[((ms.size - 1) * p).toInt()]
        return JSONObject().put("n", ms.size).put("p50_ms", "%.2f".format(q(0.5)).toDouble()).put("p90_ms", "%.2f".format(q(0.9)).toDouble())
            .put("max_ms", "%.2f".format(ms.last()).toDouble()).put("min_ms", "%.2f".format(ms.first()).toDouble())
    }

    private fun measure(key: SecretKey, size: Int, n: Int): JSONObject {
        val enc = mutableListOf<Long>(); val dec = mutableListOf<Long>()
        val aad = utf8("jarvis-wrap-v1|u_test|amk:amk:1|keystore:amk:1")
        repeat(n + 3) { i ->
            val pt = random(size)
            var t = System.nanoTime()
            val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key); updateAAD(aad) }
            val ct = c.doFinal(pt); val iv = c.iv
            val te = System.nanoTime() - t
            t = System.nanoTime()
            val d = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, iv)); updateAAD(aad) }
            val back = d.doFinal(ct)
            val td = System.nanoTime() - t
            assertArrayEquals(pt, back); assertEquals(12, iv.size)
            if (i >= 3) { enc += te; dec += td } // first 3 are warm-up
        }
        return JSONObject().put("payloadBytes", size).put("encrypt", stats(enc)).put("decrypt", stats(dec))
    }

    private fun level(key: SecretKey): String {
        val info = SecretKeyFactory.getInstance(key.algorithm, "AndroidKeyStore").getKeySpec(key, KeyInfo::class.java) as KeyInfo
        val l = when (info.securityLevel) {
            KeyProperties.SECURITY_LEVEL_STRONGBOX -> "STRONGBOX"; KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT -> "TEE"
            KeyProperties.SECURITY_LEVEL_SOFTWARE -> "SOFTWARE"; else -> "OTHER(${info.securityLevel})"
        }
        return "$l userAuthRequired=${info.isUserAuthenticationRequired}"
    }

    @Test
    fun strongBoxAesGcmNoUserAuth() {
        val out = JSONObject()
        for ((label, sb) in listOf("strongbox" to true, "tee" to false)) {
            val alias = "t3-spike-$label"
            val r = JSONObject()
            try {
                var t = System.nanoTime()
                val key = gen(alias, sb)
                r.put("keygen_ms", "%.1f".format((System.nanoTime() - t) / 1e6).toDouble())
                r.put("accepted", true).put("securityLevel", level(key))
                r.put("wrap32B", measure(key, 32, 30)).put("encrypt4KiB", measure(key, 4096, 15))
            } catch (e: StrongBoxUnavailableException) {
                r.put("accepted", false).put("error", "StrongBoxUnavailableException")
            } finally { ks.deleteEntry(alias) }
            out.put(label, r)
        }
        Out.write("keystore-android.json", out.toString(2))
        assertEquals(true, out.getJSONObject("strongbox").getBoolean("accepted"))
    }
}
