package com.jarvis.spike.crypto

import android.os.Build
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.security.KeyFactory
import java.security.Security
import java.security.spec.EncodedKeySpec
import javax.crypto.Cipher

/** Native support probe on the device. Records names, booleans and sizes only, never key bytes. */
@RunWith(AndroidJUnit4::class)
class ProbeTest {
    private fun r(f: () -> Any?): Any = try { f() ?: "null" } catch (t: Throwable) { "${t.javaClass.simpleName}: ${t.message}" }
    class RawSpec(b: ByteArray) : EncodedKeySpec(b) { override fun getFormat() = "raw" }

    @Test
    fun probe() {
        val re = Regex("(KEM|ML-?KEM|X25519|XWING|X-WING|CHACHA|HKDF|KDF|XDH)", RegexOption.IGNORE_CASE)
        val out = JSONObject()
        out.put("sdkInt", Build.VERSION.SDK_INT).put("release", Build.VERSION.RELEASE).put("model", Build.MODEL).put("securityPatch", Build.VERSION.SECURITY_PATCH)
        val provs = JSONArray()
        for (p in Security.getProviders()) {
            val hits = JSONArray()
            for (s in p.services) if (re.containsMatchIn(s.algorithm) || re.containsMatchIn(s.type)) hits.put("${s.type}.${s.algorithm}")
            provs.put(JSONObject().put("name", p.name).put("version", p.version).put("matches", hits))
        }
        out.put("providers", provs)
        // javax.crypto.KEM / KDF (JDK 21 / 24 APIs): present in the boot classpath, but are they public to apps?
        for (c in listOf("javax.crypto.KEM", "javax.crypto.KDF")) out.put(c, JSONObject()
            .put("classLoads", r { Class.forName(c); true })
            .put("publicMethods", r { Class.forName(c).methods.filter { it.declaringClass.name == c }.map { it.name }.distinct().joinToString() })
            .put("getInstance(String)", r { Class.forName(c).getMethod("getInstance", String::class.java).invoke(null, if (c.endsWith("KEM")) "XWING" else "HKDF-SHA384")?.javaClass?.name }))
        // Conscrypt X-Wing keys from the contract's raw-seed / raw-public.
        val seed = sha256(utf8("jarvis-t3-vector|recipient-seed")).copyOf(32)
        val pub = Prims.kemPublicFromSeed(seed)
        out.put("xwing", JSONObject()
            .put("KeyFactory.XWING", r { KeyFactory.getInstance("XWING").provider.name })
            .put("importRawSeed", r { KeyFactory.getInstance("XWING").generatePrivate(RawSpec(seed)).javaClass.simpleName })
            .put("pkcs8EndsWithSeed", r { KeyFactory.getInstance("XWING").generatePrivate(RawSpec(seed)).encoded.takeLast(32).toByteArray().contentEquals(seed) })
            .put("x509PublicEndsWithBcPublic", r { KeyFactory.getInstance("XWING").generatePublic(RawSpec(pub)).encoded.takeLast(1216).toByteArray().contentEquals(pub) })
            .put("hpkeSuites", r { Security.getProviders().flatMap { p -> p.services.filter { it.type == "ConscryptHpke" && it.algorithm.startsWith("XWING") }.map { it.algorithm } }.joinToString() })
            .put("rawEncapsulateApi", "none public (javax.crypto.KEM hidden); X-Wing only reachable via RFC 9180 HPKE, which is a different envelope"))
        out.put("chacha20poly1305", JSONObject()
            .put("provider", r { Cipher.getInstance("ChaCha20/Poly1305/NoPadding").provider.name })
            .put("matchesBouncyCastle", Prims.nativeChacha))
        val ikm = random(32); val info = random(1300)
        out.put("hkdfSha384", JSONObject()
            .put("nativeKdfApi", Prims.nativeHkdf)
            .put("bcEqualsPlatformHmacHkdf", Prims.hkdf384(ikm, info, Backends(), Used()).contentEquals(Prims.hkdf384PlatformHmac(ikm, info))))
        out.put("kemPath", "bouncycastle 1.87 X-Wing").put("chachaPath", if (Prims.nativeChacha) "native-conscrypt" else "bouncycastle").put("hkdfPath", "bouncycastle 1.87")
        Out.write("probe-android.json", out.toString(2))

        assertTrue("ChaCha20-Poly1305 native must agree with BC", Prims.nativeChacha)
        assertArrayEquals(Prims.hkdf384(ikm, info, Backends(), Used()), Prims.hkdf384PlatformHmac(ikm, info))
    }
}
