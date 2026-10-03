package com.jarvis.wellbeing.data.conversation

import java.io.IOException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import kotlin.coroutines.coroutineContext

/** A source of streamed Conversation turns, so the UI can be tested off-network. */
interface ConversationTurnSource {
    /**
     * Send [message] and consume the reply stream, invoking [onEvent] for every
     * parsed event. Cancelling the calling coroutine aborts the HTTP call.
     */
    suspend fun streamTurn(message: String, onEvent: (ConversationEvent) -> Unit)
}

/**
 * The pending-suggestion feed behind the chat bell (mockup C3), read and acted
 * on over the device-token Conversation API (ADR-0029).
 */
interface PendingSuggestionsSource {
    /** Pending suggestions for the current user, newest first. */
    suspend fun loadPending(): List<PendingSuggestion>

    /** Apply a suggestion through the backend's pending store. */
    suspend fun approve(id: String)

    /** Dismiss a suggestion without applying it. */
    suspend fun reject(id: String)
}

/**
 * Talks to the Conversation API under the paired device token (ADR-0029).
 *
 * `POST /api/conversation/turn` returns an SSE stream, so the client reads the
 * response body incrementally and emits parsed [ConversationEvent]s through
 * [onEvent]; cancellation of the calling coroutine aborts the HTTP call, which
 * is what a streaming turn's stop control uses.
 */
class ConversationClient(
    private val baseUrl: String,
    private val deviceToken: String,
    httpClient: OkHttpClient = defaultHttpClient(),
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
) : ConversationTurnSource, PendingSuggestionsSource {
    private val client = httpClient

    /**
     * @throws ConversationException when the device is unpaired, the server
     *   rejects the turn, or the stream breaks mid-read.
     */
    override suspend fun streamTurn(
        message: String,
        onEvent: (ConversationEvent) -> Unit,
    ) {
        if (deviceToken.isBlank()) {
            throw ConversationException("Pair the device first")
        }
        val request = Request.Builder()
            .url("$baseUrl/api/conversation/turn")
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "text/event-stream")
            .header("Cache-Control", "no-cache")
            .post(
                JSONObject().put("message", message).toString()
                    .toRequestBody(JSON_MEDIA_TYPE),
            )
            .build()

        val failure = withContext(ioDispatcher) {
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    val detail = response.body?.string().orEmpty()
                    return@use ConversationException(
                        "Conversation turn failed (${response.code}): $detail",
                    )
                }
                val source = response.body?.source() ?: return@use ConversationException(
                    "Conversation turn failed: empty response",
                )
                try {
                    val frame = StringBuilder()
                    while (true) {
                        coroutineContext.ensureActive()
                        val line = source.readUtf8Line() ?: break
                        if (line.isEmpty()) {
                            // A blank line ends a frame. Ignore keep-alive
                            // comments and genuinely empty separators.
                            if (frame.isNotEmpty()) {
                                SseParser.parseFrame(frame.toString())?.let(onEvent)
                                frame.setLength(0)
                            }
                        } else {
                            frame.append(line).append('\n')
                        }
                    }
                    if (frame.isNotEmpty()) {
                        SseParser.parseFrame(frame.toString())?.let(onEvent)
                    }
                    null
                } catch (io: IOException) {
                    ConversationException("Conversation stream interrupted: ${io.message}")
                }
            }
        }
        failure?.let { throw it }
    }

    /**
     * Read the pending-suggestion feed over the device token.
     *
     * The mobile bell and the web bell share one source: the active Conversation
     * exposes its pending suggestions alongside the thread, so `GET
     * /api/conversation` is the single device-token-reachable read (ADR-0029).
     *
     * @throws ConversationException when the device is unpaired or the read fails.
     */
    override suspend fun loadPending(): List<PendingSuggestion> {
        requireDeviceToken()
        val request = Request.Builder()
            .url("$baseUrl/api/conversation")
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "application/json")
            .get()
            .build()
        return withContext(ioDispatcher) {
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    throw ConversationException(
                        "Loading suggestions failed (${response.code})",
                    )
                }
                val body = response.body?.string().orEmpty()
                parsePending(JSONObject(body))
            }
        }
    }

    override suspend fun approve(id: String) = resolvePending(id, "approve")

    override suspend fun reject(id: String) = resolvePending(id, "reject")

    private suspend fun resolvePending(id: String, action: String) {
        requireDeviceToken()
        val request = Request.Builder()
            .url("$baseUrl/api/conversation/pending-actions/$id/$action")
            .header("Authorization", "Bearer $deviceToken")
            .post(EMPTY_BODY)
            .build()
        withContext(ioDispatcher) {
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    val detail = response.body?.string().orEmpty()
                    throw ConversationException(
                        "Could not ${action} suggestion (${response.code}): $detail",
                    )
                }
            }
        }
    }

    private fun requireDeviceToken() {
        if (deviceToken.isBlank()) {
            throw ConversationException("Pair the device first")
        }
    }

    companion object {
        private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()
        private val EMPTY_BODY = ByteArray(0).toRequestBody(null)

        fun defaultHttpClient(): OkHttpClient = OkHttpClient.Builder().build()

        /**
         * Read the pending list out of a `GET /api/conversation` body. The route
         * returns the thread with `pending_suggestions`; a shell with none, or a
         * body predating that field, yields an empty list rather than failing.
         */
        internal fun parsePending(body: JSONObject): List<PendingSuggestion> {
            val array = body.optJSONArray("pending_suggestions") ?: JSONArray()
            return (0 until array.length()).map { index ->
                PendingSuggestion.fromJson(array.getJSONObject(index))
            }
        }
    }
}

/** A turn that could not complete, with a message safe to show the user. */
class ConversationException(message: String) : IOException(message)
