package com.jarvis.spike.helper

import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test

class KeyVaultTest {
    @Test fun keystoreKeyWrapsAndUnwrapsTasksDek() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val vault = KeyVault(ctx, "instr-user")
        vault.ensureTasksDek()
        assertEquals(setOf("tasks"), vault.categories())
        val a = vault.dek("tasks")
        val b = vault.dek("tasks")
        assertEquals(a, b)
        assertEquals(43, a.length) // 32 bytes b64u, no padding
        assertTrue(vault.backend() in setOf("strongbox", "tee"))
        // Report which backend held the key (timings/levels only, never key bytes).
        android.util.Log.i("SpikeHelper", "backend=${vault.backend()} level=${vault.securityLevel()}")
        assertThrows(Exception::class.java) { vault.dek("finance") }
    }
}
