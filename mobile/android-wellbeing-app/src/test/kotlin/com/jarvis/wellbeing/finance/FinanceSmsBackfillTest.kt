package com.jarvis.wellbeing.finance

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The one-time past-SMS import (#339): bounded scan, on-device filtering, chunked
 * upload and review-only staging. No network and no Android runtime: the inbox,
 * queue and HTTP client are fakes.
 */
class FinanceSmsBackfillTest {
    private val now = 1_800_000_000_000L

    private class FakeInbox(private val messages: List<SmsInboxMessage>) : FinanceSmsInbox {
        var requestedSinceMs: Long? = null
        var requestedUntilMs: Long? = null
        var requestedLimit: Int? = null

        override fun read(sinceMs: Long, untilMs: Long, limit: Int): List<SmsInboxMessage> {
            requestedSinceMs = sinceMs
            requestedUntilMs = untilMs
            requestedLimit = limit
            return messages
                .filter { it.dateMs >= sinceMs && it.dateMs < untilMs }
                .sortedByDescending { it.dateMs }
                .take(limit)
        }
    }

    private class FakeQueue(
        initial: List<QueuedFinanceCapture> = emptyList(),
        initialCutoffMs: Long? = null,
    ) : FinanceBackfillQueue {
        val items = initial.toMutableList()
        val uploads = mutableListOf<Int>()
        var cutoffMs: Long? = initialCutoffMs
            private set

        override fun pending(source: String?): List<QueuedFinanceCapture> =
            if (source == null) items.toList() else items.filter { it.source == source }

        override fun enqueueBackfill(candidate: FinanceCaptureCandidate): Boolean {
            val queued = FinanceCapturePayload.queued(candidate)
            if (items.any { it.externalId == queued.externalId }) return false
            items.add(queued)
            while (items.size > FinanceCaptureConfig.MAX_QUEUE_ITEMS) items.removeAt(0)
            return true
        }

        override fun pendingCount(): Int = items.size

        override fun remove(externalIds: Set<String>) {
            items.removeAll { it.externalId in externalIds }
        }

        override fun recordUpload(atMs: Long, uploaded: Int, error: String?) {
            uploads.add(uploaded)
        }

        override fun backfillCutoffMs(): Long? = cutoffMs

        override fun setBackfillCutoffMs(ms: Long?) {
            cutoffMs = ms
        }
    }

    private class FakeHttp : FinanceCaptureHttpClient {
        val calls = mutableListOf<String>()
        var codes = mutableListOf(202)
        var reportServerDuplicates = false
        private var index = 0

        override fun post(url: String, json: String, bearerToken: String): FinanceCaptureHttpResult {
            calls.add(json)
            val code = codes.getOrElse(index) { codes.last() }
            index += 1
            val items = JSONObject(json).getJSONArray("items").length()
            val body = if (reportServerDuplicates && code in 200..299) {
                JSONObject().put("duplicates", items).toString()
            } else {
                "{}"
            }
            return FinanceCaptureHttpResult(code, body)
        }
    }

    private fun msg(
        id: Long,
        sender: String = "VK-HDFCBK",
        body: String = "Rs.500.00 debited from A/c XX1234 on 31-10-26 to VPA swiggy@ybl.",
        dateMs: Long = now - id * 86_400_000L,
    ) = SmsInboxMessage(id, sender, body, dateMs)

    private fun run(
        inbox: FinanceSmsInbox,
        queue: FakeQueue = FakeQueue(),
        http: FakeHttp = FakeHttp(),
        token: String = "device.token",
        nowMs: Long = now,
        isCancelled: () -> Boolean = { false },
        onProgress: (SmsBackfillProgress) -> Unit = {},
    ): Pair<SmsBackfillSummary, FakeHttp> {
        val summary = FinanceSmsBackfill.run(
            inbox = inbox,
            queue = queue,
            http = http,
            serverUrl = "https://jarvis.test",
            token = token,
            nowMs = nowMs,
            isCancelled = isCancelled,
            onProgress = onProgress,
        )
        return summary to http
    }

    @Test
    fun `scan is bounded by the one-year window and the hard message cap`() {
        val inbox = FakeInbox((1..250).map { msg(it.toLong()) })

        val (summary, _) = run(inbox)

        assertEquals(FinanceSmsBackfill.WINDOW_DAYS, 365)
        assertEquals(now - FinanceSmsBackfill.WINDOW_MS, inbox.requestedSinceMs)
        assertEquals(Long.MAX_VALUE, inbox.requestedUntilMs)
        assertEquals(FinanceSmsBackfill.MAX_SCAN, inbox.requestedLimit)
        assertEquals(FinanceSmsBackfill.MAX_IMPORT, summary.imported)
        assertTrue(summary.matched >= FinanceSmsBackfill.MAX_IMPORT)
        assertEquals(FinanceSmsBackfill.MAX_IMPORT, summary.uploaded)
    }

    @Test
    fun `allowlist and transaction filters decide what leaves the phone`() {
        val inbox = FakeInbox(
            listOf(
                msg(1),
                msg(2, sender = "AD-AMAZON", body = "Rs.500.00 debited from A/c XX1."),
                msg(3, sender = "com.whatsapp", body = "Rs.500.00 debited from A/c XX1."),
                msg(4, body = "OTP for your card is 123456. Rs.500.00"),
                msg(5, body = "Your statement is ready."),
                msg(6, body = "Payment of Rs.500.00 to Swiggy failed."),
                msg(7, body = "Rahul has requested Rs.500.00."),
            ),
        )

        val (summary, http) = run(inbox)

        assertEquals(7, summary.scanned)
        assertEquals(1, summary.matched)
        assertEquals(1, summary.imported)
        assertEquals(1, summary.uploaded)
        assertEquals(1, http.calls.size)
        val item = JSONObject(http.calls[0]).getJSONArray("items").getJSONObject(0)
        assertEquals("VK-HDFCBK", item.getString("sender"))
    }

    @Test
    fun `backfilled items upload with stage_only true`() {
        val inbox = FakeInbox(listOf(msg(1)))

        val (_, http) = run(inbox)

        val payload = JSONObject(http.calls.single())
        assertEquals("sms", payload.getString("source"))
        val item = payload.getJSONArray("items").getJSONObject(0)
        assertTrue(item.getBoolean("stage_only"))
        assertEquals(now - 86_400_000L, item.getLong("posted_at_ms"))
    }

    @Test
    fun `large imports flush in capped chunks so the queue never drops items`() {
        val queue = FakeQueue()
        val inbox = FakeInbox((1..90).map { msg(it.toLong()) })

        val (summary, http) = run(inbox, queue)

        assertEquals(90, summary.imported)
        assertEquals(90, summary.uploaded)
        assertEquals(0, queue.pendingCount())
        assertEquals(5, http.calls.size) // 40 + 40 + 10, uploader batches of 20
        assertTrue(
            http.calls.all { JSONObject(it).getJSONArray("items").length() <= FinanceCaptureConfig.MAX_BATCH_ITEMS },
        )
    }

    @Test
    fun `a completed first run resumes below its cutoff and imports nothing older`() {
        val queue = FakeQueue()
        val inbox = FakeInbox((1..3).map { msg(it.toLong()) })

        val (first, _) = run(inbox, queue)
        assertEquals(3, first.imported)
        assertTrue(first.historyComplete)
        assertEquals(0, queue.pendingCount())

        val (second, _) = run(inbox, queue)
        // The cutoff advanced past the whole window, so the next run does not
        // re-scan the same messages and reports a finished history.
        assertEquals(0, second.scanned)
        assertEquals(0, second.imported)
        assertEquals(0, second.duplicates)
        assertTrue(second.historyComplete)
    }

    @Test
    fun `identical text on different dates yields distinct captures`() {
        val body = "Rs.500.00 debited from A/c XX1234 on 31-10-26 to VPA swiggy@ybl."
        val inbox = FakeInbox(
            listOf(
                msg(1, body = body, dateMs = now - 2 * 86_400_000L),
                msg(2, body = body, dateMs = now - 86_400_000L),
            ),
        )

        val (summary, http) = run(inbox)

        assertEquals(2, summary.imported)
        // Both fit in one 20-item upload batch.
        assertEquals(1, http.calls.size)
        val items = JSONObject(http.calls.single()).getJSONArray("items")
        assertEquals(2, items.length())
        val ids = (0 until items.length()).map { items.getJSONObject(it).getString("external_id") }
        assertEquals(2, ids.toSet().size)
    }

    @Test
    fun `an unpaired device never reads the inbox`() {
        val inbox = FakeInbox(listOf(msg(1)))

        val (summary, http) = run(inbox, token = " ")

        assertEquals(FinanceCaptureUploader.ERROR_NOT_PAIRED, summary.error)
        assertNull(inbox.requestedSinceMs)
        assertTrue(http.calls.isEmpty())
    }

    @Test
    fun `cancellation stops the scan and reports what happened`() {
        val inbox = FakeInbox((1..50).map { msg(it.toLong()) })
        var checks = 0

        val (summary, _) = run(inbox, isCancelled = { checks++ > 0 })

        assertTrue(summary.cancelled)
        assertTrue(summary.scanned <= 2)
    }

    @Test
    fun `an upload failure keeps the scanned items queued for retry`() {
        val queue = FakeQueue()
        val inbox = FakeInbox((1..50).map { msg(it.toLong()) })
        // The first chunked upload fails: nothing is acknowledged, so all 40
        // scanned items stay queued for the next retry.
        val http = FakeHttp().apply { codes = mutableListOf(500) }

        val (summary, _) = run(inbox, queue, http)

        assertNotNull(summary.error)
        assertEquals(1, summary.failures)
        assertEquals(40, summary.imported)
        assertEquals(40, queue.pendingCount())
    }

    @Test
    fun `progress reports the running scan`() {
        val inbox = FakeInbox((1..25).map { msg(it.toLong()) })
        val progress = mutableListOf<SmsBackfillProgress>()

        run(inbox, onProgress = { progress.add(it) })

        assertTrue(progress.isNotEmpty())
        assertTrue(progress.last().imported > 0)
        assertEquals(25, progress.last().scanned)
    }

    @Test
    fun `a pre-existing live queue is uploaded before history is imported`() {
        val live = FinanceCaptureCandidate(
            source = "sms",
            sender = "VK-HDFCBK",
            title = null,
            body = "Rs.99.00 debited from A/c XX1234 to VPA cafe@ybl.",
            postedAtMs = now - 60_000L,
        )
        val queue = FakeQueue(listOf(FinanceCapturePayload.queued(live)))
        val inbox = FakeInbox(listOf(msg(1)))

        val (summary, _) = run(inbox, queue)

        assertEquals(2, summary.uploaded)
        assertEquals(0, queue.pendingCount())
    }

    @Test
    fun `no messages at all is a normal empty result`() {
        val (summary, http) = run(FakeInbox(emptyList()))

        assertEquals(0, summary.scanned)
        assertNull(summary.error)
        assertFalse(summary.cancelled)
        assertTrue(http.calls.isEmpty())
        assertEquals(0, summary.imported)
    }

    @Test
    fun `the cutoff advances so a second run continues with older messages`() {
        val inbox = FakeInbox((1..250).map { msg(it.toLong()) })
        val queue = FakeQueue()

        val (first, _) = run(inbox, queue = queue)

        assertEquals(FinanceSmsBackfill.MAX_IMPORT, first.imported)
        assertFalse(first.historyComplete)
        assertNotNull(queue.cutoffMs)
        assertEquals(now - 200 * 86_400_000L, queue.cutoffMs)

        val (second, _) = run(inbox, queue = queue)

        assertEquals(now - 200 * 86_400_000L, inbox.requestedUntilMs)
        assertEquals(50, second.imported)
        assertTrue(second.historyComplete)
        assertEquals(now - 250 * 86_400_000L, queue.cutoffMs)
        assertEquals(0, queue.pendingCount()) // everything uploaded and removed from the queue
    }

    @Test
    fun `a fresh queue over the same range reports server-side duplicates`() {
        val inbox = FakeInbox((1..3).map { msg(it.toLong()) })
        val first = run(inbox, queue = FakeQueue())
        assertEquals(3, first.first.imported)

        // A wiped local state re-reads the range; the server reports duplicates,
        // which the summary surfaces instead of silently double-booking.
        val http = FakeHttp()
        http.reportServerDuplicates = true
        val again = run(inbox, queue = FakeQueue(), http = http)

        assertEquals(3, again.first.imported)
        assertEquals(3, again.first.duplicates)
    }

    @Test
    fun `a completed window short-circuits before reading the inbox`() {
        val inbox = FakeInbox((1..3).map { msg(it.toLong()) })
        val queue = FakeQueue(initialCutoffMs = now - FinanceSmsBackfill.WINDOW_MS)

        val (summary, _) = run(inbox, queue = queue)

        assertNull(inbox.requestedSinceMs)
        assertTrue(summary.historyComplete)
        assertEquals(0, summary.scanned)
    }

    @Test
    fun `a filtered row still advances the cutoff so a run makes progress`() {
        val promo = SmsInboxMessage(
            id = 1,
            address = "VK-HDFCBK",
            body = "Get 10% cashback on your next purchase!",
            dateMs = now - 2 * 86_400_000L,
        )
        val txn = msg(2, dateMs = now - 86_400_000L)
        val queue = FakeQueue()
        val (first, _) = run(FakeInbox(listOf(txn, promo)), queue = queue)

        assertEquals(1, first.imported)
        assertEquals(promo.dateMs, first.processedOldestMs)
        assertEquals(promo.dateMs, queue.cutoffMs)
    }
}
