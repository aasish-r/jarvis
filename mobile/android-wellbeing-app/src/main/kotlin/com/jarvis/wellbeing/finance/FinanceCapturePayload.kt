package com.jarvis.wellbeing.finance

import java.security.MessageDigest

/** One queued capture with its stable, content-derived backend identity. */
data class QueuedFinanceCapture(
    val externalId: String,
    val source: String,
    val sender: String,
    val title: String?,
    val body: String,
    val postedAtMs: Long,
    /** Backfilled history is `true`: provenance for the one-time import (#339). */
    val stageOnly: Boolean = false,
)

/**
 * Wire encoding for `POST /api/finance/device/ingest` (#331).
 *
 * The JSON is built by hand so the filter/queue stay JVM-testable without an
 * Android runtime; the field names and caps match the backend Pydantic schema
 * (`finance/capture/schemas.py`) and the shared contract fixture.
 */
object FinanceCapturePayload {
    private const val HEX = "0123456789abcdef"

    /** Stable across retries: same source/sender/time/text → same id. */
    fun externalId(candidate: FinanceCaptureCandidate): String {
        val prefix = if (candidate.source == "sms") "s:" else "n:"
        return prefix + sha256(
            listOf(
                candidate.source,
                candidate.sender,
                candidate.postedAtMs.toString(),
                candidate.title.orEmpty(),
                candidate.body,
            ).joinToString("|"),
        ).take(32)
    }

    /** Dedupe key for repeated notification updates; ignores the post time. */
    fun contentKey(source: String, sender: String, title: String?, body: String): String =
        sha256(listOf(source, sender, title.orEmpty(), body).joinToString("|"))

    fun queued(candidate: FinanceCaptureCandidate): QueuedFinanceCapture =
        QueuedFinanceCapture(
            externalId = externalId(candidate),
            source = candidate.source,
            sender = candidate.sender,
            title = candidate.title,
            body = candidate.body,
            postedAtMs = candidate.postedAtMs,
            stageOnly = candidate.stageOnly,
        )

    fun batchJson(source: String, items: List<QueuedFinanceCapture>): String {
        val body = items.joinToString(",") { item ->
            buildString {
                append('{')
                append("\"external_id\":\"").append(escape(item.externalId)).append("\",")
                append("\"sender\":\"").append(escape(item.sender)).append("\",")
                append("\"title\":")
                if (item.title == null) {
                    append("null")
                } else {
                    append('"').append(escape(item.title)).append('"')
                }
                append(",\"body\":\"").append(escape(item.body)).append("\",")
                append("\"posted_at_ms\":").append(item.postedAtMs)
                append(",\"stage_only\":").append(item.stageOnly)
                append('}')
            }
        }
        return buildString {
            append("{\"batch_version\":1,\"source\":\"")
            append(escape(source))
            append("\",\"items\":[")
            append(body)
            append("]}")
        }
    }

    private fun sha256(value: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
        return digest.joinToString("") { byte ->
            val unsigned = byte.toInt() and 0xFF
            HEX[unsigned shr 4].toString() + HEX[unsigned and 0x0F]
        }
    }

    /** JSON string escaping for UTF-8 text (quotes, slashes and control chars). */
    internal fun escape(value: String): String {
        val out = StringBuilder(value.length)
        for (char in value) {
            when (char) {
                '\\' -> out.append("\\\\")
                '"' -> out.append("\\\"")
                '\n' -> out.append("\\n")
                '\r' -> out.append("\\r")
                '\t' -> out.append("\\t")
                else -> if (char.code < 0x20) {
                    out.append("\\u").append(String.format("%04x", char.code))
                } else {
                    out.append(char)
                }
            }
        }
        return out.toString()
    }
}
