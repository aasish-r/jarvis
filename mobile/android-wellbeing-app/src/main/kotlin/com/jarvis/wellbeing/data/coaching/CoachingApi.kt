package com.jarvis.wellbeing.data.coaching

import java.io.IOException
import java.time.LocalDate
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject

/**
 * The coaching device routes the phone writes to and reads from (ADR-0029):
 * dispositions, check-back skip, digest answers, the day line, today's snapshot
 * and the read-only preferences.
 *
 * The seed route lives under `/api/conversation`, so it stays on
 * [com.jarvis.wellbeing.data.conversation.ConversationClient]'s interface
 * (`CoachingSeedSource`) rather than being duplicated here.
 */
interface CoachingActionSource {
    /** Write one disposition; the server returns the next step and day line. */
    suspend fun dispose(request: DispositionRequest): DispositionResult

    /**
     * Defer one check-back by a day. Writes no status and no reason: "Not now"
     * is never a way to drop.
     */
    suspend fun skipCheckBack(suggestionId: String): SkipResult

    /** Answer one digest observation (`POST /api/coaching/digest/{id}/answer`). */
    suspend fun answerDigest(
        itemId: String,
        outcome: DispositionOutcome,
        reason: DispositionReason? = null,
        note: String? = null,
    )
}

/** The coaching reads the Today tab needs. */
interface CoachingTodaySource {
    suspend fun loadToday(): CoachingTodaySnapshot

    suspend fun loadDayLine(): CoachingDayLine
}

/** The read-only preferences summary the More tab shows. */
interface CoachingPreferencesSource {
    suspend fun loadPreferences(): CoachingPreferences
}

/** `POST /api/coaching/check-backs/{id}/skip`'s reply. */
data class SkipResult(val skipped: Boolean, val suppressedUntil: String?)

/**
 * A non-2xx coaching reply, carrying the status so a caller can tell a real
 * conflict (409: resolved or expired elsewhere) from a network failure.
 */
class CoachingHttpException(
    val statusCode: Int,
    val body: String,
    message: String = "Coaching request failed ($statusCode)",
) : IOException(message)

/**
 * Talks to the coaching device routes under the paired device token, using the
 * same OkHttp stack as [com.jarvis.wellbeing.data.conversation.ConversationClient].
 */
class CoachingApiClient(
    private val baseUrl: String,
    private val deviceToken: String,
    httpClient: OkHttpClient = defaultHttpClient(),
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
) : CoachingActionSource, CoachingTodaySource, CoachingPreferencesSource {
    private val client = httpClient

    override suspend fun dispose(request: DispositionRequest): DispositionResult {
        val body = JSONObject()
            .put("ref_type", request.refType.wire)
            .put("ref_id", request.refId)
            .put("outcome", request.outcome.wire)
            .put("client_action_id", request.clientActionId)
        // The server accepts a reason on every outcome, but a done outcome has
        // none: the client sends one only for moved/dropped (§5.11).
        if (request.outcome.requiresReason) {
            request.reason?.let { body.put("reason", it.wire) }
            request.note?.trim()?.takeIf { it.isNotEmpty() }?.let { body.put("note", it) }
        }
        val response = post("/api/coaching/dispositions", body)
        return CoachingJson.parseDispositionResult(JSONObject(response))
    }

    override suspend fun skipCheckBack(suggestionId: String): SkipResult {
        val response = post(
            "/api/coaching/check-backs/${encode(suggestionId)}/skip",
            JSONObject(),
        )
        return CoachingJson.parseSkip(JSONObject(response))
    }

    override suspend fun answerDigest(
        itemId: String,
        outcome: DispositionOutcome,
        reason: DispositionReason?,
        note: String?,
    ) {
        val body = JSONObject()
            .put("status", outcome.wire)
        if (outcome.requiresReason) {
            reason?.let { body.put("reason", it.wire) }
            note?.trim()?.takeIf { it.isNotEmpty() }?.let { body.put("note", it) }
        }
        post("/api/coaching/digest/${encode(itemId)}/answer", body)
    }

    override suspend fun loadToday(): CoachingTodaySnapshot {
        val response = get("/api/coaching/device/today")
        return CoachingJson.parseDeviceToday(JSONObject(response))
    }

    override suspend fun loadDayLine(): CoachingDayLine {
        val response = get("/api/coaching/day-line")
        return CoachingJson.parseDayLine(JSONObject(response))
    }

    override suspend fun loadPreferences(): CoachingPreferences {
        val response = get("/api/coaching/device/preferences")
        return CoachingJson.parsePreferences(JSONObject(response))
    }

    private suspend fun get(path: String): String {
        val request = requestBuilder(path)
            .get()
            .build()
        return execute(request)
    }

    private suspend fun post(path: String, body: JSONObject): String {
        val request = requestBuilder(path)
            .post(body.toString().toRequestBody(JSON_MEDIA_TYPE))
            .build()
        return execute(request)
    }

    private fun requestBuilder(path: String): Request.Builder {
        requireDeviceToken()
        return Request.Builder()
            .url("$baseUrl$path")
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "application/json")
    }

    private suspend fun execute(request: Request): String = withContext(ioDispatcher) {
        client.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw CoachingHttpException(
                    statusCode = response.code,
                    body = body,
                    message = "Coaching request failed (${response.code})",
                )
            }
            body
        }
    }

    private fun requireDeviceToken() {
        if (deviceToken.isBlank()) throw CoachingHttpException(401, "", "Pair the device first")
    }

    companion object {
        private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()

        fun defaultHttpClient(): OkHttpClient = OkHttpClient.Builder().build()

        /**
         * Build from the app's paired-device preferences, the same keys
         * `TodayApi` and `ConversationClient` read.
         */
        fun fromPrefs(prefs: android.content.SharedPreferences): CoachingApiClient {
            val serverUrl = prefs.getString("server_url", "https://jarvis-assist.help").orEmpty()
            val token = prefs.getString("device_token", "").orEmpty()
            return CoachingApiClient(baseUrl = serverUrl, deviceToken = token)
        }

        /**
         * The pure JSON seams, kept here so every route is parsed in one place and
         * tests never touch a socket.
         */
        internal fun encode(value: String): String =
            java.net.URLEncoder.encode(value, Charsets.UTF_8.name())
    }
}

/**
 * The HTTP-free parsers for every coaching route. Each tolerates a missing or
 * malformed block rather than failing the screen: the phone shows what the
 * server sent and nothing it did not.
 */
object CoachingJson {
    /** `POST /api/coaching/dispositions`' reply. */
    fun parseDispositionResult(json: JSONObject): DispositionResult = DispositionResult(
        item = json.optJSONObject("item")?.let(::parseItem),
        nextStep = json.optString("next_step"),
        dayLine = json.optStringOrNull("day_line"),
    )

    /** `POST /api/coaching/check-backs/{id}/skip`'s reply. */
    fun parseSkip(json: JSONObject): SkipResult = SkipResult(
        skipped = json.optBoolean("skipped", false),
        suppressedUntil = json.optStringOrNull("suppressed_until"),
    )

    /** `GET /api/coaching/day-line` / the `day_line` block of `device/today`. */
    fun parseDayLine(json: JSONObject): CoachingDayLine {
        val parsed = CoachingDayLine.parse(json)
        val empty = parsed == null ||
            (
                parsed.date == null &&
                    parsed.asOf == null &&
                    parsed.line == null &&
                    parsed.segments.isEmpty()
                )
        return if (empty) {
            CoachingDayLine(
                date = null,
                asOf = null,
                line = null,
                segments = emptyList(),
                zero = true,
            )
        } else {
            parsed!!
        }
    }

    /** `GET /api/coaching/device/today`. */
    fun parseDeviceToday(json: JSONObject): CoachingTodaySnapshot =
        CoachingTodaySnapshot.parse(json)

    /** `GET /api/coaching/device/preferences`. */
    fun parsePreferences(json: JSONObject): CoachingPreferences =
        CoachingPreferences.parse(json)

    /**
     * The seeded check-back reply (`POST /api/conversation/coaching/check-backs/
     * {id}/seed`). The message text is the coach's persisted question; it is
     * never assembled on the phone.
     */
    fun parseSeed(json: JSONObject): SeedPayload = SeedPayload(
        messageId = json.optStringOrNull("message_id"),
        message = json.optString("message"),
    )

    private fun parseItem(json: JSONObject): DispositionItem = DispositionItem(
        refType = DispositionRefType.fromWire(json.optStringOrNull("ref_type")),
        refId = json.optString("ref_id"),
        status = json.optString("status"),
        reason = DispositionReason.fromWire(json.optStringOrNull("reason")),
        title = json.optString("title"),
        minutes = if (json.isNull("minutes")) null else json.optInt("minutes"),
    )
}

/** The seed route's payload: the persisted message and its id. */
data class SeedPayload(val messageId: String?, val message: String)
