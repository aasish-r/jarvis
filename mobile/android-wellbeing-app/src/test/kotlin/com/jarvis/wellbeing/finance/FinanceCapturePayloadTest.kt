package com.jarvis.wellbeing.finance

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The upload wire shape, identity stability and JSON escaping (#331). */
class FinanceCapturePayloadTest {
    private fun candidate(
        body: String = "You paid ₹250.00 to Swiggy.",
        postedAtMs: Long = 1_793_404_800_000L,
        source: String = "phone",
        sender: String = "com.google.android.apps.nbu.paisa.user",
        title: String? = "Payment successful",
    ) = FinanceCaptureCandidate(source, sender, title, body, postedAtMs)

    @Test
    fun `external id is stable across retries and distinct across captures`() {
        val first = FinanceCapturePayload.externalId(candidate())
        val retry = FinanceCapturePayload.externalId(candidate())
        assertEquals(first, retry)
        assertTrue(first.startsWith("n:"))
        assertEquals(34, first.length)
        assertNotEquals(first, FinanceCapturePayload.externalId(candidate(body = "₹999 to Zepto.")))
        assertNotEquals(
            first,
            FinanceCapturePayload.externalId(candidate(postedAtMs = 1_793_404_900_000L)),
        )
        assertTrue(
            FinanceCapturePayload.externalId(candidate(source = "sms", sender = "VK-HDFCBK"))
                .startsWith("s:"),
        )
    }

    @Test
    fun `batch json matches the backend schema`() {
        val queued = listOf(
            FinanceCapturePayload.queued(candidate()),
            FinanceCapturePayload.queued(candidate(body = "₹99 paid to Chai Point.", title = null)),
        )
        val contract = JSONObject(FinanceCapturePayload.batchJson("phone", queued))
        assertEquals(1, contract.getInt("batch_version"))
        assertEquals("phone", contract.getString("source"))
        val items = contract.getJSONArray("items")
        assertEquals(2, items.length())
        val first = items.getJSONObject(0)
        assertEquals(
            setOf("external_id", "sender", "title", "body", "posted_at_ms"),
            first.keys().asSequence().toSet(),
        )
        assertTrue(first.getString("external_id").startsWith("n:"))
        assertEquals("com.google.android.apps.nbu.paisa.user", first.getString("sender"))
        assertEquals("Payment successful", first.getString("title"))
        assertEquals("You paid ₹250.00 to Swiggy.", first.getString("body"))
        assertEquals(1_793_404_800_000L, first.getLong("posted_at_ms"))
        assertTrue(items.getJSONObject(1).isNull("title"))
    }

    @Test
    fun `json escaping keeps quotes newlines and rupees intact`() {
        val body = "You paid \"₹250.00\" to A/B \\ shop\nsecond line\tTabbed"
        val json = FinanceCapturePayload.batchJson(
            "phone",
            listOf(FinanceCapturePayload.queued(candidate(body = body))),
        )
        val parsed = JSONObject(json)
        assertEquals(body, parsed.getJSONArray("items").getJSONObject(0).getString("body"))
    }

    @Test
    fun `content key ignores the post time but not the text`() {
        val first = FinanceCapturePayload.contentKey("phone", "pkg", "Title", "You paid ₹1.")
        val updated = FinanceCapturePayload.contentKey("phone", "pkg", "Title", "You paid ₹1.")
        val different = FinanceCapturePayload.contentKey("phone", "pkg", "Title", "You paid ₹2.")
        assertEquals(first, updated)
        assertNotEquals(first, different)
    }
}
