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
) : ConversationTurnSource {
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

    companion object {
        private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()

        fun defaultHttpClient(): OkHttpClient = OkHttpClient.Builder().build()
    }
}

/** A turn that could not complete, with a message safe to show the user. */
class ConversationException(message: String) : IOException(message)
