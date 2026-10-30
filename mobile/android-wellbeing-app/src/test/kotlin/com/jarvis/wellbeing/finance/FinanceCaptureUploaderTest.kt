package com.jarvis.wellbeing.finance

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Capped, idempotent uploads with a fake client — no network (#331). */
class FinanceCaptureUploaderTest {
    private class FakeQueue(items: List<QueuedFinanceCapture> = emptyList()) : FinanceCaptureQueue {
        val items = items.toMutableList()
        var recordedUploaded: Int? = null
        var recordedError: String? = null

        override fun pending(source: String?): List<QueuedFinanceCapture> =
            if (source == null) items.toList() else items.filter { it.source == source }

        override fun remove(externalIds: Set<String>) {
            items.removeAll { it.externalId in externalIds }
        }

        override fun recordUpload(atMs: Long, uploaded: Int, error: String?) {
            recordedUploaded = uploaded
            recordedError = error
        }
    }

    private class FakeHttp(private val codes: MutableList<Int> = mutableListOf(202)) :
        FinanceCaptureHttpClient {
        val calls = mutableListOf<Pair<String, String>>()
        private var index = 0

        override fun post(url: String, json: String, bearerToken: String): FinanceCaptureHttpResult {
            calls.add(url to json)
            val code = codes.getOrElse(index) { codes.last() }
            index += 1
            return FinanceCaptureHttpResult(code, "{}")
        }
    }

    private fun queued(index: Int, source: String = "phone"): QueuedFinanceCapture {
        val candidate = FinanceCaptureCandidate(
            source = source,
            sender = if (source == "phone") {
                "com.google.android.apps.nbu.paisa.user"
            } else {
                "VK-HDFCBK"
            },
            title = "Payment successful",
            body = "You paid ₹${index}.00 to Swiggy.",
            postedAtMs = 1_793_404_800_000L + index,
        )
        return FinanceCapturePayload.queued(candidate)
    }

    @Test
    fun `successful batch removes exactly the uploaded items`() {
        val queue = FakeQueue(listOf(queued(1), queued(2)))
        val http = FakeHttp()

        val result = FinanceCaptureUploader.flush(
            queue, "https://jarvis.test", "token", http, nowMs = 42L,
        )

        assertEquals(2, result.uploaded)
        assertNull(result.error)
        assertEquals(1, http.calls.size)
        assertEquals(0, queue.items.size)
        assertEquals(2, queue.recordedUploaded)
        assertNull(queue.recordedError)
    }

    @Test
    fun `a failed upload keeps the queue for the next retry`() {
        val queue = FakeQueue(listOf(queued(1)))
        val http = FakeHttp(mutableListOf(500))

        val result = FinanceCaptureUploader.flush(queue, "https://jarvis.test", "token", http)

        assertEquals(0, result.uploaded)
        assertTrue(result.error!!.contains("HTTP 500"))
        assertEquals(1, queue.items.size)
        assertEquals(result.error, queue.recordedError)
    }

    @Test
    fun `a revoked token stops without dropping or retrying forever`() {
        val queue = FakeQueue((1..25).map { queued(it) })
        val http = FakeHttp(mutableListOf(401))

        val result = FinanceCaptureUploader.flush(queue, "https://jarvis.test", "token", http)

        assertEquals(FinanceCaptureUploader.ERROR_REVOKED, result.error)
        assertEquals(25, queue.items.size)
        assertEquals(1, http.calls.size)
    }

    @Test
    fun `an unpaired device uploads nothing`() {
        val queue = FakeQueue(listOf(queued(1)))
        val http = FakeHttp()

        val result = FinanceCaptureUploader.flush(queue, "https://jarvis.test", " ", http)

        assertEquals(FinanceCaptureUploader.ERROR_NOT_PAIRED, result.error)
        assertTrue(http.calls.isEmpty())
        assertEquals(1, queue.items.size)
    }

    @Test
    fun `large queues are split into capped batches`() {
        val queue = FakeQueue((1..42).map { queued(it) })
        val http = FakeHttp()

        val result = FinanceCaptureUploader.flush(queue, "https://jarvis.test", "token", http)

        assertEquals(42, result.uploaded)
        assertEquals(0, queue.items.size)
        assertEquals(3, http.calls.size)
        assertTrue(
            http.calls.all { (_, json) ->
                org.json.JSONObject(json).getJSONArray("items").length() <=
                    FinanceCaptureConfig.MAX_BATCH_ITEMS
            },
        )
    }

    @Test
    fun `phone and sms batches are uploaded under their own source`() {
        val queue = FakeQueue(listOf(queued(1), queued(2, source = "sms")))
        val http = FakeHttp()

        FinanceCaptureUploader.flush(queue, "https://jarvis.test/", "token", http)

        assertEquals(0, queue.items.size)
        assertTrue(http.calls.any { (url, _) -> url == "https://jarvis.test/api/finance/device/ingest" })
        assertTrue(
            http.calls.any { (_, json) ->
                org.json.JSONObject(json).getString("source") == "sms"
            },
        )
    }
}
