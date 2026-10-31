package com.jarvis.wellbeing.finance

import com.jarvis.wellbeing.PairingApi
import com.jarvis.wellbeing.WellbeingSync

/** Minimal HTTP seam so the upload queue is testable with a fake client. */
fun interface FinanceCaptureHttpClient {
    fun post(url: String, json: String, bearerToken: String): FinanceCaptureHttpResult
}

data class FinanceCaptureHttpResult(val code: Int, val body: String)

/** Production client: the same HttpURLConnection helper every device sync uses. */
object WellbeingCaptureHttpClient : FinanceCaptureHttpClient {
    override fun post(url: String, json: String, bearerToken: String): FinanceCaptureHttpResult {
        val response = WellbeingSync.postJson(url, json, bearerToken)
        return FinanceCaptureHttpResult(response.code, response.body)
    }
}

/**
 * Uploads the filtered queue in capped batches over the existing device token.
 *
 * A successful (202) batch removes exactly the items it sent; a failure leaves
 * them queued so the next notification / manual retry resends the same external
 * ids, which the backend dedupes. Revoked tokens are surfaced quietly instead of
 * retried forever.
 */
object FinanceCaptureUploader {
    const val ERROR_NOT_PAIRED = "Pair the device first"
    const val ERROR_REVOKED = "Device token revoked. Re-pair in Settings."
    const val ERROR_NETWORK = "Upload failed. Jarvis will retry."

    /** `duplicates` is the server-reported count of already-imported items. */
    data class Result(val uploaded: Int, val error: String?, val duplicates: Int = 0)

    fun flush(
        queue: FinanceCaptureQueue,
        serverUrl: String,
        token: String,
        http: FinanceCaptureHttpClient,
        nowMs: Long = System.currentTimeMillis(),
    ): Result {
        if (token.isBlank()) return Result(0, ERROR_NOT_PAIRED)
        var uploaded = 0
        var duplicates = 0
        for (source in listOf("phone", "sms")) {
            var error: String? = null
            while (true) {
                val batch = queue.pending(source).take(FinanceCaptureConfig.MAX_BATCH_ITEMS)
                if (batch.isEmpty()) break
                val json = FinanceCapturePayload.batchJson(source, batch)
                val url = serverUrl.trimEnd('/') + FinanceCaptureConfig.INGEST_PATH
                val response = try {
                    http.post(url, json, token)
                } catch (_: Exception) {
                    queue.recordUpload(nowMs, uploaded, ERROR_NETWORK)
                    return Result(uploaded, ERROR_NETWORK)
                }
                when {
                    response.code in 200..299 -> {
                        queue.remove(batch.map { it.externalId }.toSet())
                        uploaded += batch.size
                        duplicates += duplicatesIn(response.body)
                    }
                    response.code == 401 || response.code == 403 -> {
                        queue.recordUpload(nowMs, uploaded, ERROR_REVOKED)
                        return Result(uploaded, ERROR_REVOKED, duplicates)
                    }
                    else -> {
                        error = "$ERROR_NETWORK (HTTP ${response.code})"
                        break
                    }
                }
            }
            if (error != null) {
                queue.recordUpload(nowMs, uploaded, error)
                return Result(uploaded, error, duplicates)
            }
        }
        queue.recordUpload(nowMs, uploaded, null)
        return Result(uploaded, null, duplicates)
    }

    /** The ingest report is `{duplicates: N, ...}`; a missing/unparsable body is 0. */
    private fun duplicatesIn(body: String): Int = try {
        org.json.JSONObject(body).optInt("duplicates", 0)
    } catch (_: Exception) {
        0
    }
}
