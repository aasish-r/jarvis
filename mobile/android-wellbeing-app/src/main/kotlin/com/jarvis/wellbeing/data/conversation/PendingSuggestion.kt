package com.jarvis.wellbeing.data.conversation

import java.time.OffsetDateTime
import org.json.JSONObject

/**
 * One AI suggestion awaiting the user's yes/no (web bell §5.4, mockup C3).
 *
 * The card's text *is* the task; everything the sheet needs is derived from the
 * record. [parsedData] carries the type-specific fields the web reads (notably
 * `priority`), so the high-priority treatment survives the trip to mobile.
 */
data class PendingSuggestion(
    val id: String,
    val type: String,
    val bodyText: String,
    val parsedData: Map<String, Any?> = emptyMap(),
    val goalName: String? = null,
    val inputSourceId: String? = null,
    val createdAt: String,
) {
    /**
     * Levels 4–5 keep their red label + left border (web §5.4). Levels 1–3 are
     * hidden, so a missing or non-numeric priority is not high.
     */
    val isHighPriority: Boolean
        get() = (parsedData["priority"] as? Number)?.toInt()?.let { it >= 4 } == true

    /** Shown only when the AI linked a goal; never prompted for (§5.4). */
    val goalLink: String?
        get() = goalName?.takeIf { it.isNotBlank() }

    /** `TYPE · from journal · 2m ago` — the micro metadata row (mockup C3). */
    fun metadataRow(nowMillis: Long): String {
        val parts = mutableListOf(type.uppercase())
        if (!inputSourceId.isNullOrBlank()) parts += "from journal"
        parts += formatTimeAgo(createdAt, nowMillis)
        return parts.joinToString(" · ")
    }

    companion object {
        /** Parse one suggestion from the Conversation pending payload. */
        fun fromJson(json: JSONObject): PendingSuggestion = PendingSuggestion(
            id = json.optString("id"),
            type = json.optString("type", "task"),
            bodyText = json.optString("body_text"),
            parsedData = json.optJSONObject("parsed_data").toMap(),
            goalName = json.optStringOrNull("goal_name"),
            inputSourceId = json.optStringOrNull("input_source_id"),
            createdAt = json.optString("created_at"),
        )
    }
}

/**
 * Human "2m ago" from a web-style ISO-8601 timestamp. Unknown/missing timestamps
 * fall back to "just now" rather than rendering an empty metadata row.
 */
fun formatTimeAgo(isoDate: String?, nowMillis: Long): String {
    val created = parseIsoMillis(isoDate) ?: return "just now"
    val minutes = (nowMillis - created) / 60_000L
    return when {
        minutes < 1 -> "just now"
        minutes < 60 -> "${minutes}m ago"
        minutes < 60 * 24 -> "${minutes / 60}h ago"
        else -> "${minutes / (60 * 24)}d ago"
    }
}

/**
 * The badge shows the pending count, capped at "9+" so a growing list never
 * widens the bell (web §5.1, mockup C3).
 */
fun badgeLabel(count: Int): String? = when {
    count <= 0 -> null
    count > 9 -> "9+"
    else -> count.toString()
}

private fun parseIsoMillis(value: String?): Long? {
    if (value.isNullOrBlank()) return null
    return runCatching { OffsetDateTime.parse(value).toInstant().toEpochMilli() }.getOrNull()
}

private fun JSONObject?.toMap(): Map<String, Any?> {
    if (this == null) return emptyMap()
    val out = LinkedHashMap<String, Any?>()
    for (key in keys()) out[key] = get(key)
    return out
}

private fun JSONObject.optStringOrNull(key: String): String? {
    if (!has(key) || isNull(key)) return null
    return optString(key).takeIf { it.isNotBlank() }
}
