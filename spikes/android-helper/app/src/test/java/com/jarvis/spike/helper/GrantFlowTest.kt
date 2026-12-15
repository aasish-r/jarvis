package com.jarvis.spike.helper

import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.util.Base64
import javax.crypto.KeyGenerator

class GrantFlowTest {
    private lateinit var server: MockWebServer
    private val requests = mutableListOf<RecordedRequest>()
    private val bodies = mutableListOf<String>()
    @Volatile private var ready = "[]"
    @Volatile private var grantStatus = 200

    private class MemState : StateStore {
        val m = mutableMapOf<String, String>()
        override fun get(key: String) = m[key]
        override fun put(key: String, value: String?) { if (value == null) m.remove(key) else m[key] = value }
    }
    private class MemLog : WakeLog { val rs = mutableListOf<WakeRecord>(); override fun add(r: WakeRecord) { rs.add(r) } }
    private class FakeDeks(private val cats: Set<String>) : DekSource {
        var asked = mutableListOf<String>()
        override fun categories() = cats
        override fun dek(category: String): String { asked.add(category); return "KEY-$category" }
    }

    @Before fun setUp() {
        server = MockWebServer()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requests.add(request); bodies.add(request.body.readUtf8())
                val p = request.path!!
                return when {
                    p.endsWith("/jobs/ready") -> MockResponse().setBody(ready)
                    p.endsWith("/jobs/grant") ->
                        if (grantStatus == 200) MockResponse().setBody("""[{"id":"j1","status":"done","resultCode":"ok"}]""")
                        else MockResponse().setResponseCode(grantStatus).setBody("""{"error":"x"}""")
                    else -> MockResponse().setBody("{}")
                }
            }
        }
        server.start()
    }

    @After fun tearDown() { server.shutdown() }

    private fun flow(deks: DekSource, state: StateStore = MemState(), log: WakeLog = MemLog()) =
        GrantFlow(SpikeApi(server.url("/").toString(), "tok", "u1"), deks, state, log, "pixel7-1", now = { 1_000L })

    @Test fun categoryFilterGrantsOnlyHeldCategories() {
        ready = """[{"id":"j1","kind":"nightly-summary","categories":["tasks"],"dueAt":5},
                    {"id":"j2","kind":"x","categories":["tasks","finance"],"dueAt":1}]"""
        val deks = FakeDeks(setOf("tasks"))
        val out = flow(deks).run("push", 900L)
        assertEquals(listOf("tasks"), deks.asked)
        val grantBody = JSONObject(bodies[requests.indexOfFirst { it.path!!.endsWith("/jobs/grant") }])
        assertEquals(setOf("tasks"), grantBody.getJSONObject("keys").keys().asSequence().toSet())
        assertFalse(grantBody.toString().contains("finance"))
        assertEquals("done", out.record.status)
        assertEquals(100L, out.record.pushToGrantMs)
        val stats = JSONObject(bodies.last())
        assertEquals("j1", stats.getString("jobId"))
        assertEquals("push", stats.getString("source"))
        assertEquals("Bearer tok", requests.first().getHeader("Authorization"))
        assertTrue(requests.first().path!!.startsWith("/v1/spike/u/u1/"))
    }

    @Test fun noEligibleJobsMeansNoGrantAndNoKeyUnwrap() {
        ready = """[{"id":"j2","kind":"x","categories":["finance"],"dueAt":1}]"""
        val deks = FakeDeks(setOf("tasks"))
        val out = flow(deks).run("periodic", 0L)
        assertEquals("no-eligible", out.record.status)
        assertTrue(deks.asked.isEmpty())
        assertTrue(requests.none { it.path!!.endsWith("/jobs/grant") })
    }

    @Test fun grantIdIsReusedAfterFailedGrantAndClearedAfterSuccess() {
        ready = """[{"id":"j1","kind":"nightly-summary","categories":["tasks"],"dueAt":5}]"""
        val state = MemState()
        val f = flow(FakeDeks(setOf("tasks")), state)
        grantStatus = 503
        assertThrows(ApiException::class.java) { f.run("push", 0L) }
        grantStatus = 200
        f.run("push", 0L)
        val ids = requests.indices.filter { requests[it].path!!.endsWith("/jobs/grant") }
            .map { JSONObject(bodies[it]).getString("grantId") }
        assertEquals(2, ids.size)
        assertEquals(ids[0], ids[1])
        assertNull(state.get("pendingGrant"))
        // A later, separate grant gets a fresh id.
        f.run("push", 0L)
        val ids2 = requests.indices.filter { requests[it].path!!.endsWith("/jobs/grant") }
            .map { JSONObject(bodies[it]).getString("grantId") }
        assertNotEquals(ids[0], ids2.last())
    }

    @Test fun wrapFormatRoundTripAndAadBinding() {
        val kek = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        val enc = { b: ByteArray -> Base64.getUrlEncoder().withoutPadding().encodeToString(b) }
        val dec = { s: String -> Base64.getUrlDecoder().decode(s) }
        val dek = ByteArray(32) { it.toByte() }
        val stored = WrapFormat.wrap(kek, "ks:helper:1", "u1", "dek:tasks:1", dek, enc)
        assertTrue(stored.startsWith("w1.ks:helper:1."))
        assertArrayEquals(dek, WrapFormat.unwrap(kek, "u1", "dek:tasks:1", stored, dec))
        assertThrows(Exception::class.java) { WrapFormat.unwrap(kek, "u1", "dek:journal:1", stored, dec) }
        assertThrows(Exception::class.java) { WrapFormat.unwrap(kek, "u2", "dek:tasks:1", stored, dec) }
    }
}
