package com.jarvis.wellbeing.data.coaching

import java.time.LocalDate
import java.time.OffsetDateTime
import org.json.JSONArray
import org.json.JSONObject

/** One stored disposition on a day item, exactly as the server returns it. */
data class DayItemDisposition(
    val status: String,
    val reason: DispositionReason?,
    val note: String?,
)

/**
 * One item from `GET /api/coaching/device/today` — something the day still needs
 * a decision on. [refType]/[refId] are what a disposition is written against;
 * the phone never synthesises either.
 */
data class CoachingDayItem(
    val refType: DispositionRefType?,
    val refId: String,
    val title: String,
    val status: String,
    val minutes: Int?,
    val disposition: DayItemDisposition?,
) {
    val isUnresolved: Boolean get() = disposition == null

    /** `status · 45 min` — the quiet sub-line the day-close list shows. */
    fun detailLine(): String {
        val base = status.ifBlank { "open" }
        return minutes?.let { "$base · $it min" } ?: base
    }

    /** The one-tap `Done` eligibility: a real ref and no decision yet. */
    val canDispose: Boolean get() = refType != null && refId.isNotBlank() && isUnresolved
}

/** One observation in the daily digest (#186). */
data class CoachingDigestItem(
    val id: String,
    val kind: String,
    val statement: String,
    val question: String,
    val status: String,
    val carriedFrom: LocalDate?,
    val answerReason: DispositionReason?,
) {
    val isPending: Boolean get() = status == "pending"
}

/** The digest block: at most [cap] observations, the server's carry-over included. */
data class CoachingDigest(
    val items: List<CoachingDigestItem> = emptyList(),
    val cap: Int = 3,
) {
    val pending: List<CoachingDigestItem> get() = items.filter { it.isPending }

    /** What the sheet may show: never more than the server's cap. */
    val visible: List<CoachingDigestItem> get() = items.take(cap.coerceAtLeast(0))

    val isEmpty: Boolean get() = items.isEmpty()
}

/**
 * `GET /api/coaching/device/today`: the day line, the items needing a decision,
 * and the digest, all computed server-side from the same service the web uses.
 */
data class CoachingTodaySnapshot(
    val date: LocalDate?,
    val asOf: OffsetDateTime?,
    val dayLine: CoachingDayLine?,
    val items: List<CoachingDayItem>,
    val digest: CoachingDigest,
) {
    val unresolved: List<CoachingDayItem> get() = items.filter { it.isUnresolved }

    fun isFor(today: LocalDate): Boolean = date == today

    /** The cached snapshot's wire shape, so a same-day snapshot can be re-read. */
    fun toJson(): JSONObject = JSONObject()
        .put("date", date?.toString())
        .put("as_of", asOf?.toString())
        .put("day_line", dayLine?.let(::dayLineJson))
        .put(
            "items",
            JSONArray().apply {
                items.forEach { item ->
                    put(
                        JSONObject()
                            .put("ref_type", item.refType?.wire)
                            .put("ref_id", item.refId)
                            .put("title", item.title)
                            .put("status", item.status)
                            .put("minutes", item.minutes)
                            .put(
                                "disposition",
                                item.disposition?.let { disposition ->
                                    JSONObject()
                                        .put("status", disposition.status)
                                        .put("reason", disposition.reason?.wire)
                                        .put("note", disposition.note)
                                },
                            ),
                    )
                }
            },
        )
        .put(
            "digest",
            JSONObject()
                .put("cap", digest.cap)
                .put(
                    "items",
                    JSONArray().apply {
                        digest.items.forEach { item ->
                            put(
                                JSONObject()
                                    .put("id", item.id)
                                    .put("kind", item.kind)
                                    .put("statement", item.statement)
                                    .put("question", item.question)
                                    .put("status", item.status)
                                    .put("carried_from", item.carriedFrom?.toString())
                                    .put("answer_reason", item.answerReason?.wire),
                            )
                        }
                    },
                ),
        )

    companion object {
        fun parse(json: JSONObject): CoachingTodaySnapshot = CoachingTodaySnapshot(
            date = parseLocalDate(json.optStringOrNull("date")),
            asOf = json.optStringOrNull("as_of")?.let(::parseInstant),
            dayLine = CoachingDayLine.parse(json.optJSONObject("day_line")),
            items = json.optJSONArray("items").toDayItems(),
            digest = parseDigest(json.optJSONObject("digest")),
        )

        private fun parseDigest(json: JSONObject?): CoachingDigest {
            if (json == null) return CoachingDigest()
            // The server's cap is the truth (including zero); only a payload that
            // predates the field falls back to the design's three.
            val cap = if (json.has("cap")) {
                json.optInt("cap", 0).coerceAtLeast(0)
            } else {
                3
            }
            return CoachingDigest(
                items = json.optJSONArray("items").toDigestItems(),
                cap = cap,
            )
        }
    }
}

/** The render state of Today's coaching block; a failure is always quiet. */
sealed interface CoachingTodayState {
    data object Hidden : CoachingTodayState

    data object Loading : CoachingTodayState

    /**
     * A snapshot to render. [fromCache] is true when the network read failed and
     * the same local day's last snapshot is being shown; [offline] disables the
     * actions in either case. Never a different day's snapshot.
     */
    data class Ready(
        val snapshot: CoachingTodaySnapshot,
        val fromCache: Boolean,
        val offline: Boolean,
    ) : CoachingTodayState
}

/**
 * Choose what Today's coaching block may show. Pure so the date and cache rules
 * are testable without a device: a cached snapshot is only ever used when it is
 * for the same local day, and a successful read replaces it entirely.
 */
fun todayCoachingState(
    remote: Result<CoachingTodaySnapshot?>,
    cached: CoachingTodaySnapshot?,
    today: LocalDate,
    offline: Boolean,
): CoachingTodayState {
    remote.fold(
        onSuccess = { snapshot ->
            return if (snapshot != null && snapshot.isFor(today)) {
                CoachingTodayState.Ready(snapshot, fromCache = false, offline = offline)
            } else {
                CoachingTodayState.Hidden
            }
        },
        onFailure = {
            return if (cached != null && cached.isFor(today)) {
                CoachingTodayState.Ready(cached, fromCache = true, offline = offline)
            } else {
                CoachingTodayState.Hidden
            }
        },
    )
}

private fun JSONArray?.toDayItems(): List<CoachingDayItem> {
    if (this == null) return emptyList()
    val out = ArrayList<CoachingDayItem>(length())
    for (i in 0 until length()) {
        val row = optJSONObject(i) ?: continue
        val refId = row.optStringOrNull("ref_id") ?: continue
        out.add(
            CoachingDayItem(
                refType = DispositionRefType.fromWire(row.optStringOrNull("ref_type")),
                refId = refId,
                title = row.optString("title"),
                status = row.optString("status"),
                minutes = if (row.isNull("minutes")) null else row.optInt("minutes"),
                disposition = row.optJSONObject("disposition")?.let { disposition ->
                    DayItemDisposition(
                        status = disposition.optString("status"),
                        reason = DispositionReason.fromWire(disposition.optStringOrNull("reason")),
                        note = disposition.optStringOrNull("note"),
                    )
                },
            ),
        )
    }
    return out
}

private fun JSONArray?.toDigestItems(): List<CoachingDigestItem> {
    if (this == null) return emptyList()
    val out = ArrayList<CoachingDigestItem>(length())
    for (i in 0 until length()) {
        val row = optJSONObject(i) ?: continue
        val id = row.optStringOrNull("id") ?: continue
        out.add(
            CoachingDigestItem(
                id = id,
                kind = row.optString("kind"),
                statement = row.optString("statement"),
                question = row.optString("question"),
                status = row.optString("status", "pending"),
                carriedFrom = parseLocalDate(row.optStringOrNull("carried_from")),
                answerReason = DispositionReason.fromWire(row.optStringOrNull("answer_reason")),
            ),
        )
    }
    return out
}

private fun dayLineJson(line: CoachingDayLine): JSONObject = JSONObject()
    .put("date", line.date?.toString())
    .put("as_of", line.asOf?.toString())
    .put("line", line.line)
    .put("zero", line.zero)
    .put(
        "segments",
        JSONArray().apply {
            line.segments.forEach { segment ->
                put(JSONObject().put("kind", segment.kind).put("text", segment.text))
            }
        },
    )
