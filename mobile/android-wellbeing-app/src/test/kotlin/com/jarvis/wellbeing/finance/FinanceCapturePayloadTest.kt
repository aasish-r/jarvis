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
            setOf("external_id", "sender", "title", "body", "posted_at_ms", "stage_only"),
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
    fun `live captures serialize stage_only false`() {
        val json = FinanceCapturePayload.batchJson(
            "phone",
            listOf(FinanceCapturePayload.queued(candidate())),
        )
        val item = JSONObject(json).getJSONArray("items").getJSONObject(0)
        assertEquals(false, item.getBoolean("stage_only"))
    }

    @Test
    fun `backfilled history serializes stage_only true per item`() {
        val backfill = candidate(source = "sms", sender = "VK-HDFCBK").copy(stageOnly = true)
        val json = FinanceCapturePayload.batchJson(
            "sms",
            listOf(
                FinanceCapturePayload.queued(backfill),
                FinanceCapturePayload.queued(candidate()),
            ),
        )
        val items = JSONObject(json).getJSONArray("items")
        assertEquals(true, items.getJSONObject(0).getBoolean("stage_only"))
        assertEquals(false, items.getJSONObject(1).getBoolean("stage_only"))
    }

    @Test
    fun `the shared contract fixture's stage_only semantics are wired through`() {
        val text = requireNotNull(
            javaClass.classLoader.getResource("finance_device_capture_contract.json"),
        ).readText(Charsets.UTF_8)
        val cases = JSONObject(text).getJSONArray("cases")
        var backfillCases = 0
        for (index in 0 until cases.length()) {
            val case = cases.getJSONObject(index)
            val expected = case.getJSONObject("expect").getJSONObject("client")
            if (!expected.getBoolean("eligible")) continue
            val stageOnly = case.optBoolean("stage_only", false)
            val draft = FinanceTransactionFilter.classify(
                source = case.getString("source"),
                sender = case.getString("sender"),
                title = if (case.isNull("title")) null else case.getString("title"),
                body = case.getString("body"),
                postedAtMs = case.getLong("posted_at_ms"),
            ) ?: continue
            val payload = JSONObject(
                FinanceCapturePayload.batchJson(
                    case.getString("source"),
                    listOf(FinanceCapturePayload.queued(draft.copy(stageOnly = stageOnly))),
                ),
            )
            assertEquals(
                case.getString("name"),
                stageOnly,
                payload.getJSONArray("items").getJSONObject(0).getBoolean("stage_only"),
            )
            if (stageOnly) backfillCases += 1
        }
        // The fixture's history-import cases (high and low confidence) are shared
        // with the backend; every eligible non-import case stays stage_only false.
        assertEquals(2, backfillCases)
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
