package com.jarvis.wellbeing.finance

import android.content.Context
import android.provider.Telephony
import com.jarvis.wellbeing.PairingApi

/** One existing SMS inbox row, as the one-time import sees it. */
data class SmsInboxMessage(
    val id: Long,
    val address: String,
    val body: String,
    val dateMs: Long,
)

/**
 * The provider seam for the SMS inbox. Production reads `content://sms/inbox`;
 * tests inject a fake list so scan/cap/window logic stays JVM-testable.
 */
fun interface FinanceSmsInbox {
    /** Newest-first rows with date >= [sinceMs], at most [limit] rows. */
    fun read(sinceMs: Long, limit: Int): List<SmsInboxMessage>
}

/** Progress for the More screen while the one-time import runs. */
data class SmsBackfillProgress(
    val scanned: Int,
    val matched: Int,
    val imported: Int,
    val uploaded: Int,
)

/** What one backfill run did. `imported` = newly queued; `uploaded` = accepted by the server. */
data class SmsBackfillSummary(
    val scanned: Int = 0,
    val matched: Int = 0,
    val imported: Int = 0,
    val alreadyQueued: Int = 0,
    val uploaded: Int = 0,
    val duplicates: Int = 0,
    val failures: Int = 0,
    val cancelled: Boolean = false,
    val error: String? = null,
)

/** Injectable seam so the More screen's state machine is testable without an inbox. */
fun interface FinanceSmsBackfillRunner {
    fun run(context: Context, onProgress: (SmsBackfillProgress) -> Unit): SmsBackfillSummary
}

/**
 * One-time past-SMS import for Money (#339).
 *
 * Reads the existing inbox **on this phone** newest-first inside a bounded window
 * and message count, keeps only rows that pass the same live
 * [FinanceTransactionFilter] (allowlisted sender, amount, payment verb; OTPs,
 * failures and payment requests dropped), and uploads each as `stage_only` so
 * the server stages it in the Money review strip instead of auto-booking.
 *
 * The loop is chunked: enqueue a small batch, flush it through the existing
 * uploader, repeat — so the 200-item queue never drops a capture. A re-run
 * re-uses the same content-derived `external_id` (dedupe here and idempotency on
 * the server), while identical SMS on different dates keep distinct ids.
 */
object FinanceSmsBackfill {
    const val WINDOW_DAYS: Int = FinanceCaptureConfig.BACKFILL_WINDOW_DAYS
    const val MAX_SCAN: Int = FinanceCaptureConfig.BACKFILL_MAX_SCAN
    const val MAX_IMPORT: Int = FinanceCaptureConfig.BACKFILL_MAX_IMPORT
    const val FLUSH_EVERY: Int = FinanceCaptureConfig.BACKFILL_FLUSH_EVERY
    const val WINDOW_MS: Long = WINDOW_DAYS.toLong() * 24L * 60L * 60L * 1000L

    fun run(
        inbox: FinanceSmsInbox,
        queue: FinanceBackfillQueue,
        http: FinanceCaptureHttpClient,
        serverUrl: String,
        token: String,
        nowMs: Long,
        isCancelled: () -> Boolean = { false },
        onProgress: (SmsBackfillProgress) -> Unit = {},
    ): SmsBackfillSummary {
        if (token.isBlank()) {
            return SmsBackfillSummary(error = FinanceCaptureUploader.ERROR_NOT_PAIRED)
        }

        var scanned = 0
        var matched = 0
        var imported = 0
        var alreadyQueued = 0
        var uploaded = 0
        var duplicates = 0
        var failures = 0
        var cancelled = false
        var error: String? = null

        fun report(): SmsBackfillSummary = SmsBackfillSummary(
            scanned = scanned,
            matched = matched,
            imported = imported,
            alreadyQueued = alreadyQueued,
            uploaded = uploaded,
            duplicates = duplicates,
            failures = failures,
            cancelled = cancelled,
            error = error,
        )

        fun emitProgress() {
            onProgress(
                SmsBackfillProgress(
                    scanned = scanned,
                    matched = matched,
                    imported = imported,
                    uploaded = uploaded,
                ),
            )
        }

        /** Send what is queued now and fold the report into the running totals. */
        fun flushChunk(): Boolean {
            val result = FinanceCaptureUploader.flush(queue, serverUrl, token, http, nowMs)
            uploaded += result.uploaded
            duplicates += result.duplicates
            emitProgress()
            if (result.error != null) {
                failures += 1
                error = result.error
                return false
            }
            return true
        }

        // Clear the live queue first so the bounded store has room for history and
        // the imported count reflects only this run.
        if (!flushChunk()) return report()

        val rows = inbox.read(nowMs - WINDOW_MS, MAX_SCAN)
        for (row in rows) {
            if (isCancelled()) {
                cancelled = true
                break
            }
            if (scanned >= MAX_SCAN) break
            scanned += 1

            val candidate = FinanceTransactionFilter.classify(
                source = "sms",
                sender = row.address,
                title = null,
                body = row.body,
                postedAtMs = row.dateMs,
            )
            if (candidate == null) {
                if (scanned % 20 == 0) emitProgress()
                continue
            }
            matched += 1
            if (imported >= MAX_IMPORT) break

            val queued = candidate.copy(stageOnly = true)
            if (!queue.enqueueBackfill(queued)) {
                alreadyQueued += 1
                continue
            }
            imported += 1
            if (imported % FLUSH_EVERY == 0 && !flushChunk()) return report()
            if (scanned % 20 == 0) emitProgress()
        }

        if (imported > 0 && imported % FLUSH_EVERY != 0 && error == null) {
            flushChunk()
        }
        emitProgress()
        return report()
    }
}

/** The production inbox: the device's SMS database, newest first, bounded. */
class AndroidFinanceSmsInbox(private val context: Context) : FinanceSmsInbox {
    override fun read(sinceMs: Long, limit: Int): List<SmsInboxMessage> {
        if (limit <= 0) return emptyList()
        val projection = arrayOf(
            Telephony.Sms._ID,
            Telephony.Sms.ADDRESS,
            Telephony.Sms.BODY,
            Telephony.Sms.DATE,
        )
        val cursor = context.contentResolver.query(
            Telephony.Sms.Inbox.CONTENT_URI,
            projection,
            "${Telephony.Sms.DATE} >= ?",
            arrayOf(sinceMs.toString()),
            "${Telephony.Sms.DATE} DESC",
        ) ?: return emptyList()

        val messages = ArrayList<SmsInboxMessage>(minOf(limit, 200))
        cursor.use {
            val idIndex = it.getColumnIndexOrThrow(Telephony.Sms._ID)
            val addressIndex = it.getColumnIndexOrThrow(Telephony.Sms.ADDRESS)
            val bodyIndex = it.getColumnIndexOrThrow(Telephony.Sms.BODY)
            val dateIndex = it.getColumnIndexOrThrow(Telephony.Sms.DATE)
            while (it.moveToNext() && messages.size < limit) {
                val address = it.getString(addressIndex) ?: continue
                val body = it.getString(bodyIndex) ?: continue
                messages.add(
                    SmsInboxMessage(
                        id = it.getLong(idIndex),
                        address = address,
                        body = body,
                        dateMs = it.getLong(dateIndex),
                    ),
                )
            }
        }
        return messages
    }
}

/** Production runner: real inbox, the stored device token and uploader, one-time marker. */
object DefaultFinanceSmsBackfillRunner : FinanceSmsBackfillRunner {
    override fun run(context: Context, onProgress: (SmsBackfillProgress) -> Unit): SmsBackfillSummary {
        val prefs = PairingApi.prefs(context)
        val store = FinanceCaptureStore.forContext(context)
        val summary = FinanceSmsBackfill.run(
            inbox = AndroidFinanceSmsInbox(context),
            queue = store,
            http = WellbeingCaptureHttpClient,
            serverUrl = PairingApi.storedServerUrl(prefs),
            token = PairingApi.storedToken(prefs),
            nowMs = System.currentTimeMillis(),
            onProgress = onProgress,
        )
        return summary
    }
}
