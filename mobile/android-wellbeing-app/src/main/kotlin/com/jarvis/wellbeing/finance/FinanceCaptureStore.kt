package com.jarvis.wellbeing.finance

import android.content.Context
import android.content.SharedPreferences
import com.jarvis.wellbeing.PairingApi
import org.json.JSONArray
import org.json.JSONObject

/** The queue surface the uploader needs; the Android store and test fakes share it. */
interface FinanceCaptureQueue {
    fun pending(source: String? = null): List<QueuedFinanceCapture>
    fun remove(externalIds: Set<String>)
    fun recordUpload(atMs: Long, uploaded: Int, error: String?)
}

/**
 * Extra queue surface for the one-time SMS inbox import (#339).
 *
 * Backfill dedupes on the stable external id rather than content: two identical
 * "Rs.500 debited" SMS from different dates are different payments, while a
 * re-run of the same historical message keeps the same id and is skipped here
 * (and is idempotent on the server either way).
 */
interface FinanceBackfillQueue : FinanceCaptureQueue {
    fun enqueueBackfill(candidate: FinanceCaptureCandidate): Boolean

    fun pendingCount(): Int

    /** Exclusive upper bound (epoch ms) of history already handled; null = none yet. */
    fun backfillCutoffMs(): Long?

    /** Persist how far back the import has processed so the next run continues older. */
    fun setBackfillCutoffMs(ms: Long?)
}

/**
 * The filtered-capture queue and its tiny upload-status record (#331).
 *
 * Only allowlisted, filtered transaction texts ever enter this store; the full
 * notification stream is never persisted or uploaded. The queue is bounded and
 * de-duplicated by content so repeated notification updates post once. Turning
 * SMS capture off drops any queued SMS evidence, matching the consent model.
 */
class FinanceCaptureStore(private val prefs: SharedPreferences) :
    FinanceCaptureQueue,
    FinanceBackfillQueue {
    override fun pending(source: String?): List<QueuedFinanceCapture> {
        val raw = prefs.getString(FinanceCaptureConfig.PREF_QUEUE, null) ?: return emptyList()
        val items = try {
            decode(raw)
        } catch (_: Exception) {
            emptyList()
        }
        return if (source == null) items else items.filter { it.source == source }
    }

    /**
     * Queue one filtered capture. Returns false when it is already queued (the
     * same notification re-posted / the same SMS seen again).
     */
    fun enqueue(candidate: FinanceCaptureCandidate): Boolean {
        val items = pending().toMutableList()
        val key = FinanceCapturePayload.contentKey(
            candidate.source,
            candidate.sender,
            candidate.title,
            candidate.body,
        )
        if (items.any { existingKey(it) == key }) return false
        items.add(FinanceCapturePayload.queued(candidate))
        while (items.size > FinanceCaptureConfig.MAX_QUEUE_ITEMS) {
            items.removeAt(0)
        }
        save(items)
        return true
    }

    /**
     * Queue one historical capture, deduped by its external id only. Live
     * capture keeps the content dedupe above; history import must not collapse
     * identical amount-only messages sent on different dates.
     */
    override fun enqueueBackfill(candidate: FinanceCaptureCandidate): Boolean {
        val queued = FinanceCapturePayload.queued(candidate)
        val items = pending().toMutableList()
        if (items.any { it.externalId == queued.externalId }) return false
        items.add(queued)
        while (items.size > FinanceCaptureConfig.MAX_QUEUE_ITEMS) {
            items.removeAt(0)
        }
        save(items)
        return true
    }

    override fun remove(externalIds: Set<String>) {
        if (externalIds.isEmpty()) return
        save(pending().filterNot { it.externalId in externalIds })
    }

    /** Drops queued captures for one source (SMS opt-out). */
    fun clearSource(source: String) {
        save(pending().filterNot { it.source == source })
    }

    /** Unpair / explicit reset: no captured text outlives the pairing. */
    fun clear() {
        save(emptyList())
        prefs.edit()
            .remove(FinanceCaptureConfig.PREF_LAST_UPLOAD_MS)
            .remove(FinanceCaptureConfig.PREF_LAST_UPLOAD_COUNT)
            .remove(FinanceCaptureConfig.PREF_LAST_ERROR)
            .remove(FinanceCaptureConfig.PREF_BACKFILL_LAST_AT)
            .remove(FinanceCaptureConfig.PREF_BACKFILL_CUTOFF_MS)
            .apply()
    }

    override fun recordUpload(atMs: Long, uploaded: Int, error: String?) {
        prefs.edit()
            .putLong(FinanceCaptureConfig.PREF_LAST_UPLOAD_MS, atMs)
            .putInt(FinanceCaptureConfig.PREF_LAST_UPLOAD_COUNT, uploaded)
            .apply()
        if (error == null) {
            prefs.edit().remove(FinanceCaptureConfig.PREF_LAST_ERROR).apply()
        } else {
            prefs.edit().putString(FinanceCaptureConfig.PREF_LAST_ERROR, error).apply()
        }
    }

    override fun pendingCount(): Int = pending().size

    fun lastUploadAtMs(): Long? =
        prefs.getLong(FinanceCaptureConfig.PREF_LAST_UPLOAD_MS, 0L).takeIf { it > 0L }

    fun lastUploadCount(): Int = prefs.getInt(FinanceCaptureConfig.PREF_LAST_UPLOAD_COUNT, 0)

    fun lastError(): String? =
        prefs.getString(FinanceCaptureConfig.PREF_LAST_ERROR, null)?.takeIf { it.isNotEmpty() }

    /** When the owner last ran the one-time inbox import, or null if never. */
    fun lastBackfillAtMs(): Long? =
        prefs.getLong(FinanceCaptureConfig.PREF_BACKFILL_LAST_AT, 0L).takeIf { it > 0L }

    fun markBackfill(atMs: Long) {
        prefs.edit().putLong(FinanceCaptureConfig.PREF_BACKFILL_LAST_AT, atMs).apply()
    }

    override fun backfillCutoffMs(): Long? =
        prefs.getLong(FinanceCaptureConfig.PREF_BACKFILL_CUTOFF_MS, 0L).takeIf { it > 0L }

    override fun setBackfillCutoffMs(ms: Long?) {
        prefs.edit().apply {
            if (ms == null) remove(FinanceCaptureConfig.PREF_BACKFILL_CUTOFF_MS)
            else putLong(FinanceCaptureConfig.PREF_BACKFILL_CUTOFF_MS, ms)
        }.apply()
    }

    fun smsOptIn(): Boolean = prefs.getBoolean(FinanceCaptureConfig.PREF_SMS_OPT_IN, false)

    fun setSmsOptIn(enabled: Boolean) {
        prefs.edit().putBoolean(FinanceCaptureConfig.PREF_SMS_OPT_IN, enabled).apply()
        if (!enabled) {
            clearSource("sms")
            setBackfillCutoffMs(null)
        }
    }

    private fun existingKey(item: QueuedFinanceCapture): String =
        FinanceCapturePayload.contentKey(item.source, item.sender, item.title, item.body)

    private fun save(items: List<QueuedFinanceCapture>) {
        val array = JSONArray()
        for (item in items) {
            array.put(
                JSONObject().apply {
                    put("external_id", item.externalId)
                    put("source", item.source)
                    put("sender", item.sender)
                    put("title", item.title ?: JSONObject.NULL)
                    put("body", item.body)
                    put("posted_at_ms", item.postedAtMs)
                    put("stage_only", item.stageOnly)
                },
            )
        }
        prefs.edit().putString(FinanceCaptureConfig.PREF_QUEUE, array.toString()).apply()
    }

    private fun decode(raw: String): List<QueuedFinanceCapture> {
        val array = JSONArray(raw)
        val items = ArrayList<QueuedFinanceCapture>(array.length())
        for (index in 0 until array.length()) {
            val row = array.getJSONObject(index)
            items.add(
                QueuedFinanceCapture(
                    externalId = row.getString("external_id"),
                    source = row.getString("source"),
                    sender = row.getString("sender"),
                    title = if (row.isNull("title")) null else row.getString("title"),
                    body = row.getString("body"),
                    postedAtMs = row.getLong("posted_at_ms"),
                    stageOnly = row.optBoolean("stage_only", false),
                ),
            )
        }
        return items
    }

    companion object {
        fun forContext(context: Context): FinanceCaptureStore =
            FinanceCaptureStore(PairingApi.prefs(context))
    }
}
