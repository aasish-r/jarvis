package com.jarvis.spike.helper

import android.content.Context
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyInfo
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec
import java.security.SecureRandom

private fun b64u(b: ByteArray) = Base64.encodeToString(b, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)
private fun unb64u(s: String) = Base64.decode(s, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)

/** crypto.md section 1 wrapping: "w1.<kekId>.<b64u iv>.<b64u ct||tag>", AAD binds user, wrapped key id and kek id. */
object WrapFormat {
    fun aad(userId: String, wrappedKeyId: String, kekId: String) = "jarvis-wrap-v1|$userId|$wrappedKeyId|$kekId".toByteArray()

    fun wrap(kek: SecretKey, kekId: String, userId: String, wrappedKeyId: String, key: ByteArray, enc: (ByteArray) -> String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, kek) // Keystore keys generate their own IV
        c.updateAAD(aad(userId, wrappedKeyId, kekId))
        val ct = c.doFinal(key)
        return "w1.$kekId.${enc(c.iv)}.${enc(ct)}"
    }

    fun unwrap(kek: SecretKey, userId: String, wrappedKeyId: String, stored: String, dec: (String) -> ByteArray): ByteArray {
        val p = stored.split(".")
        require(p.size == 4 && p[0] == "w1") { "bad wrapped key" }
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.DECRYPT_MODE, kek, GCMParameterSpec(128, dec(p[2])))
        c.updateAAD(aad(userId, wrappedKeyId, p[1]))
        return c.doFinal(dec(p[3]))
    }
}

/** AndroidKeyStore AES-256-GCM key (StrongBox if present, else TEE), no user-auth requirement. */
class KeyVault(private val ctx: Context, private val userId: String) : DekSource {
    private val prefs = ctx.getSharedPreferences("vault", Context.MODE_PRIVATE)
    private val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    private val alias = "helper-wrap-key"
    private val kekId = "ks:helper:1"

    fun backend(): String = prefs.getString("backend", "none") ?: "none"

    fun ensureKey(): SecretKey {
        (ks.getKey(alias, null) as? SecretKey)?.let { return it }
        val key = try { generate(true).also { prefs.edit().putString("backend", "strongbox").apply() } }
        catch (e: StrongBoxUnavailableException) { generate(false).also { prefs.edit().putString("backend", "tee").apply() } }
        prefs.edit().putString("securityLevel", securityLevel(key)).apply()
        return key
    }

    private fun generate(strongBox: Boolean): SecretKey {
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setKeySize(256)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setUserAuthenticationRequired(false)
            .setIsStrongBoxBacked(strongBox)
            .build()
        val g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        g.init(spec)
        return g.generateKey()
    }

    fun securityLevel(key: SecretKey): String {
        val info = SecretKeyFactory.getInstance(key.algorithm, "AndroidKeyStore").getKeySpec(key, KeyInfo::class.java) as KeyInfo
        return when (info.securityLevel) {
            KeyProperties.SECURITY_LEVEL_STRONGBOX -> "STRONGBOX"
            KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT -> "TEE"
            KeyProperties.SECURITY_LEVEL_SOFTWARE -> "SOFTWARE"
            else -> "level-${info.securityLevel}"
        }
    }

    fun securityLevel(): String = prefs.getString("securityLevel", "unknown") ?: "unknown"

    /** First launch: create the keystore key and a random `tasks` DEK wrapped by it. Idempotent. */
    fun ensureTasksDek() {
        val kek = ensureKey()
        if (prefs.getString("wrapped.tasks", null) != null) return
        val dek = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val stored = WrapFormat.wrap(kek, kekId, userId, "dek:tasks:1", dek, ::b64u)
        dek.fill(0)
        prefs.edit().putString("wrapped.tasks", stored).apply()
    }

    override fun categories(): Set<String> =
        if (prefs.getString("wrapped.tasks", null) != null) setOf("tasks") else emptySet()

    override fun dek(category: String): String {
        val stored = prefs.getString("wrapped.$category", null) ?: error("no key for $category")
        val raw = WrapFormat.unwrap(ensureKey(), userId, "dek:$category:1", stored, ::unb64u)
        return b64u(raw).also { raw.fill(0) }
    }
}
