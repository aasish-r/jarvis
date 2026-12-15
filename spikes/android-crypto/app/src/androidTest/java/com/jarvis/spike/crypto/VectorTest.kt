package com.jarvis.spike.crypto

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith

/** Shared vectors (spikes/contracts/vectors) on the device, plus android-sealed vectors for TS to open. */
@RunWith(AndroidJUnit4::class)
class VectorTest {
    private fun load(name: String): JSONArray =
        JSONArray(InstrumentationRegistry.getInstrumentation().context.assets.open(name).bufferedReader().readText())
    private fun objs(a: JSONArray) = (0 until a.length()).map { a.getJSONObject(it) }
    private val combos = listOf("auto" to Backends(), "fallback" to Backends.FALLBACK)

    @Test
    fun fieldVectors() {
        val v = objs(load("field.json")); assertTrue(v.isNotEmpty())
        for (x in v) {
            val dek = B64u.d(x.getString("dek"))
            assertEquals(x.getString("plaintext"), Field.decrypt(dek, x.getString("table"), x.getString("rowId"), x.getString("column"), x.getString("stored")))
            assertEquals(x.getString("stored"), Field.encrypt(dek, x.getString("keyId"), x.getString("table"), x.getString("rowId"), x.getString("column"), x.getString("plaintext"), B64u.d(x.getString("iv"))))
            expectFail { Field.decrypt(dek, x.getString("table"), x.getString("rowId") + "x", x.getString("column"), x.getString("stored")) }
        }
    }

    @Test
    fun wrapVectors() {
        val v = objs(load("wrap.json")); assertTrue(v.isNotEmpty())
        for (x in v) {
            val kek = B64u.d(x.getString("kek"))
            val k = Wrap.unwrap(kek, x.getString("kekId"), x.getString("userId"), x.getString("wrappedKeyId"), x.getString("stored"))
            assertArrayEquals(B64u.d(x.getString("key")), k)
            assertEquals(x.getString("stored"), Wrap.wrap(kek, x.getString("kekId"), x.getString("userId"), x.getString("wrappedKeyId"), k, B64u.d(x.getString("iv"))))
            expectFail { Wrap.unwrap(kek, x.getString("kekId"), x.getString("userId") + "x", x.getString("wrappedKeyId"), x.getString("stored")) }
        }
    }

    @Test
    fun sealVectorsOpenOnAndroid() {
        val v = objs(load("seal.json")); assertTrue(v.isNotEmpty())
        val by = mutableMapOf<String, Int>()
        for (x in v) for ((label, b) in combos) {
            val seed = B64u.d(x.getString("recipientSeed"))
            assertArrayEquals("recipientPublic vs seed", B64u.d(x.getString("recipientPublic")), Prims.kemPublicFromSeed(seed))
            val used = Used()
            val pt = Seal.open(Envelope.of(x.getJSONObject("envelope")), seed, x.getString("keyId"), B64u.d(x.getString("extraAad")), b, used)
            assertEquals("${x.getString("sealedBy")} $label", x.getString("plaintext"), String(pt, Charsets.UTF_8))
            if (label == "auto") by.merge(x.getString("sealedBy"), 1, Int::plus)
        }
        Out.write("seal-opened-android.json", JSONObject(by as Map<*, *>).toString())
        assertTrue("workerd-sealed vectors", (by["workerd"] ?: 0) > 0)
        assertTrue("chromium-sealed vectors", (by["chromium"] ?: 0) > 0)
        assertTrue("android-sealed vectors (merge android-seal.json via crypto/scripts/gen-vectors.ts --android)", (by["android"] ?: 0) > 0)
    }

    /** Seals one android vector per workerd vector (same suite, extraAad, plaintext); TS opens them after adb pull. */
    @Test
    fun androidSeals() {
        val seed = sha256(utf8("jarvis-t3-vector|recipient-seed")).copyOf(32)
        val pub = Prims.kemPublicFromSeed(seed)
        val out = JSONArray()
        for (x in objs(load("seal.json")).filter { it.getString("sealedBy") == "workerd" }) {
            assertEquals(x.getString("recipientSeed"), B64u.e(seed))
            val extra = B64u.d(x.getString("extraAad")); val pt = x.getString("plaintext")
            val used = Used()
            val env = Seal.seal(x.getString("suite"), pub, x.getString("keyId"), utf8(pt), extra, Backends(), used)
            assertEquals(pt, String(Seal.open(env, seed, x.getString("keyId"), extra, Backends.FALLBACK), Charsets.UTF_8))
            out.put(JSONObject().put("suite", x.getString("suite")).put("recipientSeed", B64u.e(seed)).put("recipientPublic", B64u.e(pub))
                .put("keyId", x.getString("keyId")).put("extraAad", x.getString("extraAad")).put("plaintext", pt).put("sealedBy", "android")
                .put("envelope", env.toJson()))
        }
        assertTrue(out.length() > 0)
        Out.write("android-seal.json", out.toString(2))
    }

    @Test
    fun rejectsTamperingAndDowngrade() {
        val seed = random(32); val pub = Prims.kemPublicFromSeed(seed); val extra = utf8("jarvis-seal-v1|u1|t")
        for (suite in Seal.SUITES) {
            val e = Seal.seal(suite, pub, "seal:amk:1", utf8("x"), extra)
            assertEquals("x", String(Seal.open(e, seed, "seal:amk:1", extra)))
            fun flip(s: String) = B64u.e(B64u.d(s).also { it[it.size - 1] = (it[it.size - 1].toInt() xor 1).toByte() })
            expectFail { Seal.open(e.copy(ct = flip(e.ct)), seed, "seal:amk:1", extra) }
            expectFail { Seal.open(e.copy(c = flip(e.c)), seed, "seal:amk:1", extra) }
            expectFail { Seal.open(e.copy(iv = flip(e.iv)), seed, "seal:amk:1", extra) }
            expectFail { Seal.open(e, seed, "seal:amk:2", extra) }
            expectFail { Seal.open(e, random(32), "seal:amk:1", extra) }
            expectFail { Seal.open(e, seed, "seal:amk:1", utf8("jarvis-seal-v1|u2|t")) }
            for (h in listOf("""{"version":1,"suite":"x25519-hkdf-sha256-aes256gcm","keyId":"seal:amk:1"}""",
                             """{"version":2,"suite":"$suite","keyId":"seal:amk:1"}""",
                             """{"version":1,"suite":"$suite","keyId":"seal:amk:1","kem":"X25519"}""",
                             """{"version":1, "suite":"$suite","keyId":"seal:amk:1"}"""))
                expectFail { Seal.open(e.copy(h = B64u.e(utf8(h))), seed, "seal:amk:1", extra) }
        }
        expectFail { Seal.seal("x25519-hkdf-sha256-aes256gcm", pub, "seal:amk:1", utf8("x"), extra) }
        expectFail { Seal.seal(Seal.CHACHA, random(32), "seal:amk:1", utf8("x"), extra) } // a classical X25519 key is refused
        // No native raw X-Wing KEM on Android: demanding it fails closed instead of downgrading.
        expectFail { Seal.seal(Seal.CHACHA, pub, "seal:amk:1", utf8("x"), extra, Backends(kem = Choice.NATIVE)) }
        expectFail { Seal.seal(Seal.CHACHA, pub, "seal:amk:1", utf8("x"), extra, Backends(hkdf = Choice.NATIVE)) }
    }

    private fun expectFail(f: () -> Unit) {
        try { f() } catch (_: Throwable) { return }
        fail("expected failure")
    }
}
