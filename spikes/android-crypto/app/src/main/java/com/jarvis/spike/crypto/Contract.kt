package com.jarvis.spike.crypto

// Kotlin implementation of spikes/contracts/crypto.md §1–§3 for the T3 spike. Throwaway.
// Native JCA (Conscrypt) where Android has the primitive with a usable public API; otherwise
// BouncyCastle implementing the SAME algorithm byte for byte. No classical-only path exists:
// the only KEM is X-Wing (MLKEM768-X25519), and when no implementation is available it throws.

import org.bouncycastle.crypto.digests.SHA384Digest
import org.bouncycastle.crypto.generators.HKDFBytesGenerator
import org.bouncycastle.crypto.modes.ChaCha20Poly1305
import org.bouncycastle.crypto.params.AEADParameters
import org.bouncycastle.crypto.params.HKDFParameters
import org.bouncycastle.crypto.params.KeyParameter
import org.bouncycastle.pqc.crypto.xwing.XWingKEMExtractor
import org.bouncycastle.pqc.crypto.xwing.XWingKEMGenerator
import org.bouncycastle.pqc.crypto.xwing.XWingPrivateKeyParameters
import org.bouncycastle.pqc.crypto.xwing.XWingPublicKeyParameters
import org.json.JSONObject
import java.nio.ByteBuffer
import java.security.Key
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec

object B64u {
    private val enc = Base64.getUrlEncoder().withoutPadding()
    private val ok = Regex("^[A-Za-z0-9_-]*$")
    fun e(b: ByteArray): String = enc.encodeToString(b)
    fun d(s: String): ByteArray {
        require(ok.matches(s) && s.length % 4 != 1) { "bad b64u" }
        val b = Base64.getUrlDecoder().decode(s)
        require(e(b) == s) { "non-canonical b64u" }
        return b
    }
}

fun utf8(s: String): ByteArray = s.toByteArray(Charsets.UTF_8)
fun len32(x: ByteArray): ByteArray = ByteBuffer.allocate(4).putInt(x.size).array()
fun concat(vararg p: ByteArray): ByteArray = p.fold(ByteArray(0)) { a, b -> a + b }
private val rng = SecureRandom()
fun random(n: Int) = ByteArray(n).also { rng.nextBytes(it) }

enum class Choice { AUTO, NATIVE, FALLBACK }
data class Backends(val kem: Choice = Choice.AUTO, val chacha: Choice = Choice.AUTO, val hkdf: Choice = Choice.AUTO) {
    companion object { val FALLBACK = Backends(Choice.FALLBACK, Choice.FALLBACK, Choice.FALLBACK) }
}
class Used { var kem: String? = null; var aead: String? = null; var hkdf: String? = null
    override fun toString() = "kem=$kem aead=$aead hkdf=$hkdf" }

object Prims {
    const val KEM_PUBLIC_LEN = 1216
    const val KEM_SEED_LEN = 32
    const val KEM_CAPSULE_LEN = 1120

    /**
     * Android 17 has XWING key types in Conscrypt and an XWING HPKE suite, but no public raw
     * KEM API (javax.crypto.KEM is hidden from apps), so there is no native encapsulate/decapsulate
     * that matches the contract. See FINDINGS.md.
     */
    val nativeKem: Boolean = false

    /** Conscrypt ChaCha20-Poly1305, cross-checked against BouncyCastle before it is trusted. */
    val nativeChacha: Boolean by lazy {
        runCatching {
            val k = ByteArray(32) { it.toByte() }; val iv = ByteArray(12) { 7 }; val aad = byteArrayOf(1); val pt = byteArrayOf(1, 2, 3)
            chachaNative(true, k, iv, pt, aad).contentEquals(chachaBc(true, k, iv, pt, aad))
        }.getOrDefault(false)
    }

    /** javax.crypto.KDF exists on API 37 but is hidden from apps; there is no public native HKDF. */
    val nativeHkdf: Boolean = false

    private fun pick(c: Choice, native: Boolean, what: String): Boolean = when (c) {
        Choice.FALLBACK -> false
        Choice.NATIVE -> if (native) true else throw IllegalStateException("native $what unavailable (fail closed)")
        Choice.AUTO -> native
    }

    // ---- KEM: X-Wing ---------------------------------------------------------
    fun kemPublicFromSeed(seed: ByteArray): ByteArray {
        require(seed.size == KEM_SEED_LEN) { "bad recipient seed length" }
        return XWingPrivateKeyParameters(seed).publicKeyParameters.encoded
    }

    fun encapsulate(pub: ByteArray, b: Backends, used: Used): Pair<ByteArray, ByteArray> {
        require(pub.size == KEM_PUBLIC_LEN) { "bad recipient public key length" }
        pick(b.kem, nativeKem, "MLKEM768-X25519")
        used.kem = "bouncycastle"
        val s = XWingKEMGenerator(rng).generateEncapsulated(XWingPublicKeyParameters(pub))
        return s.secret to s.encapsulation
    }

    fun decapsulate(seed: ByteArray, capsule: ByteArray, b: Backends, used: Used): ByteArray {
        require(seed.size == KEM_SEED_LEN) { "bad recipient seed length" }
        require(capsule.size == KEM_CAPSULE_LEN) { "bad capsule length" }
        pick(b.kem, nativeKem, "MLKEM768-X25519")
        used.kem = "bouncycastle"
        return XWingKEMExtractor(XWingPrivateKeyParameters(seed)).extractSecret(capsule)
    }

    // ---- HKDF-SHA-384 (salt empty, 32-byte output) ------------------------------
    fun hkdf384(ikm: ByteArray, info: ByteArray, b: Backends, used: Used): ByteArray {
        pick(b.hkdf, nativeHkdf, "HKDF-SHA-384")
        used.hkdf = "bouncycastle"
        val g = HKDFBytesGenerator(SHA384Digest())
        g.init(HKDFParameters(ikm, ByteArray(0), info))
        return ByteArray(32).also { g.generateBytes(it, 0, 32) }
    }

    /** RFC 5869 over the platform's HmacSHA384, used only to cross-check BouncyCastle. */
    fun hkdf384PlatformHmac(ikm: ByteArray, info: ByteArray): ByteArray {
        val m = Mac.getInstance("HmacSHA384")
        m.init(SecretKeySpec(ByteArray(48), "HmacSHA384")) // empty salt = HashLen zeros
        val prk = m.doFinal(ikm)
        m.init(SecretKeySpec(prk, "HmacSHA384"))
        m.update(info); m.update(1)
        return m.doFinal().copyOf(32)
    }

    // ---- AEADs ---------------------------------------------------------------
    fun aesGcm(enc: Boolean, key: Key, iv: ByteArray, data: ByteArray, aad: ByteArray): ByteArray {
        require(iv.size == 12) { "bad iv length" }
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(if (enc) Cipher.ENCRYPT_MODE else Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, iv))
        c.updateAAD(aad)
        return c.doFinal(data)
    }
    fun aesGcm(enc: Boolean, key: ByteArray, iv: ByteArray, data: ByteArray, aad: ByteArray): ByteArray {
        require(key.size == 32) { "AES key must be 256 bits" }
        return aesGcm(enc, SecretKeySpec(key, "AES"), iv, data, aad)
    }

    fun chacha(enc: Boolean, key: ByteArray, iv: ByteArray, data: ByteArray, aad: ByteArray, b: Backends, used: Used): ByteArray {
        require(key.size == 32 && iv.size == 12) { "bad chacha key/iv" }
        return if (pick(b.chacha, nativeChacha, "ChaCha20-Poly1305")) { used.aead = "native-conscrypt"; chachaNative(enc, key, iv, data, aad) }
        else { used.aead = "bouncycastle"; chachaBc(enc, key, iv, data, aad) }
    }

    private fun chachaNative(enc: Boolean, key: ByteArray, iv: ByteArray, data: ByteArray, aad: ByteArray): ByteArray {
        val c = Cipher.getInstance("ChaCha20/Poly1305/NoPadding")
        c.init(if (enc) Cipher.ENCRYPT_MODE else Cipher.DECRYPT_MODE, SecretKeySpec(key, "ChaCha20"), IvParameterSpec(iv))
        c.updateAAD(aad)
        return c.doFinal(data)
    }

    private fun chachaBc(enc: Boolean, key: ByteArray, iv: ByteArray, data: ByteArray, aad: ByteArray): ByteArray {
        val c = ChaCha20Poly1305()
        c.init(enc, AEADParameters(KeyParameter(key), 128, iv, aad))
        val out = ByteArray(c.getOutputSize(data.size))
        val n = c.processBytes(data, 0, data.size, out, 0)
        return out.copyOf(n + c.doFinal(out, n)) // doFinal throws InvalidCipherTextException on a bad tag
    }
}

private val KEY_ID = Regex("^[a-z]+:[a-z]+:[0-9]+$")
fun checkKeyId(id: String): String { require(KEY_ID.matches(id)) { "bad keyId" }; return id }

// ---- §1 wrapping ---------------------------------------------------------------
object Wrap {
    fun aad(userId: String, wrappedKeyId: String, kekId: String) = utf8("jarvis-wrap-v1|$userId|$wrappedKeyId|$kekId")

    fun wrap(kek: ByteArray, kekId: String, userId: String, wrappedKeyId: String, key: ByteArray, iv: ByteArray = random(12)): String {
        checkKeyId(kekId); checkKeyId(wrappedKeyId)
        return "w1.$kekId.${B64u.e(iv)}.${B64u.e(Prims.aesGcm(true, kek, iv, key, aad(userId, wrappedKeyId, kekId)))}"
    }

    fun unwrap(kek: ByteArray, kekId: String, userId: String, wrappedKeyId: String, stored: String): ByteArray {
        val p = stored.split('.')
        require(p.size == 4 && p[0] == "w1") { "bad wrapped key format" }
        require(p[1] == kekId) { "kekId mismatch" }
        return Prims.aesGcm(false, kek, B64u.d(p[2]), B64u.d(p[3]), aad(userId, wrappedKeyId, checkKeyId(kekId)))
    }
}

// ---- §2 field encryption ---------------------------------------------------------
object Field {
    fun aad(table: String, rowId: String, column: String, keyId: String) = utf8("jarvis-field-v1|$table|$rowId|$column|$keyId")

    fun encrypt(dek: ByteArray, keyId: String, table: String, rowId: String, column: String, plaintext: String, iv: ByteArray = random(12)): String {
        checkKeyId(keyId)
        return "f1.$keyId.${B64u.e(iv)}.${B64u.e(Prims.aesGcm(true, dek, iv, utf8(plaintext), aad(table, rowId, column, keyId)))}"
    }

    fun decrypt(dek: ByteArray, table: String, rowId: String, column: String, stored: String): String {
        val p = stored.split('.')
        require(p.size == 4 && p[0] == "f1") { "bad field format" }
        val keyId = checkKeyId(p[1])
        return String(Prims.aesGcm(false, dek, B64u.d(p[2]), B64u.d(p[3]), aad(table, rowId, column, keyId)), Charsets.UTF_8)
    }
}

// ---- §3 sealed envelope -------------------------------------------------------------
data class Envelope(val h: String, val c: String, val iv: String, val ct: String) {
    fun toJson(): JSONObject = JSONObject().put("h", h).put("c", c).put("iv", iv).put("ct", ct)
    companion object { fun of(o: JSONObject) = Envelope(o.getString("h"), o.getString("c"), o.getString("iv"), o.getString("ct")) }
}

object Seal {
    const val CHACHA = "mlkem768-x25519-hkdf-sha384-chacha20poly1305"
    const val AESGCM = "mlkem768-x25519-hkdf-sha384-aes256gcm"
    val SUITES = listOf(CHACHA, AESGCM)

    private fun checkSuite(s: Any?): String { require(s is String && s in SUITES) { "suite not allowed" }; return s }

    fun aad(header: ByteArray, capsule: ByteArray, extraAad: ByteArray) = concat(len32(header), header, len32(capsule), capsule, extraAad)

    private fun aead(enc: Boolean, suite: String, key: ByteArray, iv: ByteArray, data: ByteArray, aad: ByteArray, b: Backends, used: Used): ByteArray =
        if (suite == CHACHA) Prims.chacha(enc, key, iv, data, aad, b, used)
        else { used.aead = "native-aesgcm"; Prims.aesGcm(enc, key, iv, data, aad) }

    fun seal(suite: String, recipientPublic: ByteArray, keyId: String, plaintext: ByteArray, extraAad: ByteArray, b: Backends = Backends(), used: Used = Used()): Envelope {
        checkSuite(suite); checkKeyId(keyId)
        // Built by hand so the bytes are exactly {"version":1,"suite":..,"keyId":..} (suite and keyId need no escaping).
        val header = utf8("{\"version\":1,\"suite\":\"$suite\",\"keyId\":\"$keyId\"}")
        val (ss, capsule) = Prims.encapsulate(recipientPublic, b, used)
        val aad = aad(header, capsule, extraAad)
        val key = Prims.hkdf384(ss, aad, b, used); ss.fill(0)
        val iv = random(12)
        val ct = aead(true, suite, key, iv, plaintext, aad, b, used); key.fill(0)
        return Envelope(B64u.e(header), B64u.e(capsule), B64u.e(iv), B64u.e(ct))
    }

    fun open(e: Envelope, recipientSeed: ByteArray, keyId: String, extraAad: ByteArray, b: Backends = Backends(), used: Used = Used()): ByteArray {
        val header = B64u.d(e.h)
        val h = JSONObject(String(header, Charsets.UTF_8))
        require(h.keys().asSequence().toSet() == setOf("version", "suite", "keyId")) { "bad header fields" }
        require(h.get("version") == 1) { "unsupported version" }
        val suite = checkSuite(h.get("suite"))
        require(h.get("keyId") == keyId) { "keyId mismatch" }
        val capsule = B64u.d(e.c); val iv = B64u.d(e.iv)
        require(iv.size == 12) { "bad iv length" }
        val ss = Prims.decapsulate(recipientSeed, capsule, b, used)
        val aad = aad(header, capsule, extraAad)
        val key = Prims.hkdf384(ss, aad, b, used); ss.fill(0)
        try { return aead(false, suite, key, iv, B64u.d(e.ct), aad, b, used) } finally { key.fill(0) }
    }
}

fun sha256(b: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(b)
