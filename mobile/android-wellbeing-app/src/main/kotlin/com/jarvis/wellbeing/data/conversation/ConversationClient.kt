package com.jarvis.wellbeing.data.conversation

import com.jarvis.wellbeing.data.coaching.CoachingJson
import com.jarvis.wellbeing.data.coaching.SeedPayload
import java.io.IOException
import java.time.LocalDate
import java.util.concurrent.TimeUnit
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
     * Send [message], optionally with an [attachment] image (#137), and consume
     * the reply stream, invoking [onEvent] for every parsed event. Cancelling
     * the calling coroutine aborts the HTTP call.
     *
     * When [attachment] is present its cached bytes are read and sent inline as
     * base64 alongside the text; a null attachment keeps the turn text-only.
     */
    suspend fun streamTurn(
        message: String,
        attachment: PendingAttachment? = null,
        onEvent: (ConversationEvent) -> Unit,
    )
}

/**
 * Reads the persisted thread — messages plus their applied actions — so a
 * reload (and, after a turn, the undo chips) can be rendered over the device
 * token (mockup A1/B3, ADR-0029).
 */
interface ConversationThreadSource {
    /** The active Conversation's messages and their actions, oldest first. */
    suspend fun loadThread(): List<ChatMessage>

    /** Reverse an applied action through the Conversation API. */
    suspend fun undo(actionId: String)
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
 * The write surface behind the native View Components (ADR-0030, #127): a
 * task-list row completes, a planner block is accepted, and a staged
 * confirmation is approved or rejected. All three go over the device-token
 * Conversation API, so the same trust spine the web uses decides how a write
 * applies.
 */
interface ConversationActionsSource {
    /**
     * Invoke a View Component's allowlisted action (`POST
     * /api/conversation/actions/invoke`). Returns the server's outcome: a plain
     * write or a newly staged confirmation the caller must render.
     */
    suspend fun invokeViewAction(
        componentId: String,
        actionId: String,
        params: JSONObject,
    ): ViewActionOutcome

    /** Approve a staged pending action; the server executes it. */
    suspend fun approvePending(id: String)

    /** Reject a staged pending action without applying it. */
    suspend fun rejectPending(id: String)
}

/**
 * The journal write behind the no-loss fallback (#138): when a Conversation turn
 * matches no Capability, its text is offered as a journal entry and accepting
 * writes a real `input_sources` record through the notes/journal domain.
 *
 * NOTE (backend gap): the journal domain's `PUT /api/journal/{date}` is guarded
 * by `get_current_user` (JWT only), so a paired device token is rejected with
 * `401`. The call is implemented against that route so it works the moment the
 * route admits device tokens (or a device-token Conversation route is added);
 * until then the ViewModel surfaces the failure and keeps the text preserved.
 */
interface JournalCaptureSource {
    /** Upsert a journal entry for [date] holding [text]. */
    suspend fun saveJournalEntry(date: LocalDate, text: String)
}

/**
 * The seeded coaching check-back (#190): opening a bell card appends the coach's
 * persisted question to the Conversation. The seed is user-initiated by
 * definition — the bell only pulls — and idempotent per staged check-back, so a
 * re-tap (including after process death) returns the same message instead of a
 * second question; the ViewModel's in-memory guard only saves the round-trip.
 */
interface CoachingSeedSource {
    /**
     * Ask the server to append the check-back's question.
     *
     * @throws ConversationConflictException when the card was resolved or has
     *   expired elsewhere (409), so the caller can refresh the bell and drop it.
     * @throws ConversationException on any other failure.
     */
    suspend fun seedCheckBack(suggestionId: String): SeedPayload

    /**
     * Open a Money bell item (`finance_renewal`, `finance_review`) in the
     * Conversation (#536): the server seeds the item's own Pane and the caller
     * reloads the thread. Same 409 contract as [seedCheckBack].
     */
    suspend fun openSuggestion(suggestionId: String) {
        throw ConversationException("Opening this item isn't available in this build.")
    }
}

/** A 409 from the seed route: the check-back is no longer ours to open. */
class ConversationConflictException(message: String) : ConversationException(message)

/**
 * The result of a View Component action: either it applied, or it staged a
 * confirmation the thread now has to render (mirrors `InvokeActionResponse`).
 */
data class ViewActionOutcome(
    val status: String,
    val pendingActionId: String? = null,
    val confirmation: ViewComponent? = null,
) {
    val needsConfirmation: Boolean get() = status == "pending"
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
) : ConversationTurnSource, PendingSuggestionsSource, ConversationThreadSource,
    ConversationActionsSource, JournalCaptureSource, CoachingSeedSource {
    private val client = httpClient

    /**
     * The client used only for the turn stream.
     *
     * A turn is SSE, and a healthy stream can sit quiet for a long time while
     * the model thinks: the server's own LLM timeout is 30s and it retries, so
     * prod has shown 47s stalls between events. OkHttp's default 10s read
     * timeout would abort such a turn mid-thought (`SocketTimeoutException:
     * timeout`), the server would cancel and roll back, and the action would
     * never execute. 120s tolerates any legitimate quiet period while still
     * bounding a truly dead connection. Derived from the injected client so its
     * connection pool, interceptors, connect and call timeouts still apply;
     * every unary call keeps using the injected client unchanged.
     */
    private val streamClient = httpClient.newBuilder()
        .readTimeout(STREAM_READ_TIMEOUT_SECONDS, TimeUnit.SECONDS)
        .build()

    /**
     * @throws ConversationException when the device is unpaired, the server
     *   rejects the turn, or the stream breaks mid-read.
     */
    override suspend fun streamTurn(
        message: String,
        attachment: PendingAttachment?,
        onEvent: (ConversationEvent) -> Unit,
    ) {
        if (deviceToken.isBlank()) {
            throw ConversationException("Pair the device first")
        }
        // #137: carry the attached photo inline as base64 alongside the text.
        // encodeTurnAttachment throws when the cached file cannot be read, so a
        // failed read surfaces as a failed turn instead of a ghost image.
        val body = JSONObject().put("message", message)
        encodeTurnAttachment(attachment)?.let { payload ->
            body.put(
                "attachment",
                JSONObject()
                    .put("media_type", payload.mediaType)
                    .put("data", payload.data),
            )
        }
        val request = Request.Builder()
            .url("$baseUrl/api/conversation/turn")
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "text/event-stream")
            .header("Cache-Control", "no-cache")
            .post(body.toString().toRequestBody(JSON_MEDIA_TYPE))
            .build()

        val failure = withContext(ioDispatcher) {
            streamClient.newCall(request).execute().use { response ->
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

    /**
     * Read the persisted transcript with each message's recorded actions, so a
     * reload restores the undo chips (mockup A1/B3).
     *
     * @throws ConversationException when the device is unpaired or the read fails.
     */
    override suspend fun loadThread(): List<ChatMessage> {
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
                        "Loading the conversation failed (${response.code})",
                    )
                }
                val body = response.body?.string().orEmpty()
                parseThread(JSONObject(body))
            }
        }
    }

    /**
     * Reverse an applied action through `POST /api/conversation/actions/{id}/undo`
     * (ADR-0029). The backend appends an "Undone — …" marker, so the caller
     * reloads the thread afterwards.
     *
     * @throws ConversationException when the device is unpaired, the action is
     *   not undoable, or the call fails.
     */
    override suspend fun undo(actionId: String) {
        requireDeviceToken()
        val request = Request.Builder()
            .url("$baseUrl/api/conversation/actions/$actionId/undo")
            .header("Authorization", "Bearer $deviceToken")
            .post(EMPTY_BODY)
            .build()
        withContext(ioDispatcher) {
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    val detail = response.body?.string().orEmpty()
                    throw ConversationException(
                        "Could not undo that action (${response.code}): $detail",
                    )
                }
            }
        }
    }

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

    /**
     * Invoke a View Component action through the Conversation trust spine
     * (`POST /api/conversation/actions/invoke`, ADR-0030). A destructive
     * capability comes back as `pending`; the response carries the confirmation
     * View Component inline, so the thread can render it without a refetch.
     *
     * @throws ConversationException when the device is unpaired, the action is
     *   not allowlisted for the component, or the write fails.
     */
    override suspend fun invokeViewAction(
        componentId: String,
        actionId: String,
        params: JSONObject,
    ): ViewActionOutcome {
        requireDeviceToken()
        val body = JSONObject()
            .put("component_id", componentId)
            .put("action_id", actionId)
            .put("params", params)
            .toString()
        val request = Request.Builder()
            .url("$baseUrl/api/conversation/actions/invoke")
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "application/json")
            .post(body.toRequestBody(JSON_MEDIA_TYPE))
            .build()
        return withContext(ioDispatcher) {
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    val detail = response.body?.string().orEmpty()
                    throw ConversationException(
                        "Could not apply that action (${response.code}): $detail",
                    )
                }
                parseActionOutcome(JSONObject(response.body?.string().orEmpty()))
            }
        }
    }

    /** Approve a staged destructive action (`POST /pending-actions/{id}/approve`). */
    override suspend fun approvePending(id: String) = resolvePending(id, "approve")

    /** Reject a staged destructive action (`POST /pending-actions/{id}/reject`). */
    override suspend fun rejectPending(id: String) = resolvePending(id, "reject")

    /**
     * Write the no-loss journal fallback (#138).
     *
     * Targets the journal domain's upsert route, `PUT /api/journal/{date}`. That
     * route currently authenticates with `get_current_user` (JWT only), so a
     * device token is rejected with `401` — the response detail is surfaced so
     * the gap is legible rather than swallowed. Once the route admits device
     * tokens this succeeds unchanged.
     *
     * @throws ConversationException when the device is unpaired or the write fails.
     */
    override suspend fun saveJournalEntry(date: LocalDate, text: String) {
        requireDeviceToken()
        val body = JSONObject().put("text", text).toString()
        val request = Request.Builder()
            .url("$baseUrl/api/journal/$date")
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "application/json")
            .put(body.toRequestBody(JSON_MEDIA_TYPE))
            .build()
        withContext(ioDispatcher) {
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    val detail = response.body?.string().orEmpty()
                    throw ConversationException(
                        "Could not save to your journal (${response.code}): $detail",
                    )
                }
            }
        }
    }

    /**
     * Open a coaching check-back (`POST
     * /api/conversation/coaching/check-backs/{id}/seed`). The server appends the
     * coach's persisted question and returns it; the phone never composes the
     * question. A 409 means the card was resolved or expired elsewhere, which is
     * its own outcome so the bell can be refreshed and the card dropped.
     */
    override suspend fun seedCheckBack(suggestionId: String): SeedPayload {
        requireDeviceToken()
        val request = Request.Builder()
            .url("$baseUrl/api/conversation/coaching/check-backs/$suggestionId/seed")
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "application/json")
            .post(EMPTY_BODY)
            .build()
        return withContext(ioDispatcher) {
            client.newCall(request).execute().use { response ->
                val body = response.body?.string().orEmpty()
                when {
                    response.isSuccessful ->
                        CoachingJson.parseSeed(JSONObject(body))

                    response.code == 409 ->
                        throw ConversationConflictException(
                            "That check-back is no longer open: $body",
                        )

                    else -> throw ConversationException(
                        "Opening that check-back failed (${response.code}): $body",
                    )
                }
            }
        }
    }

    /**
     * Open a Money bell item (`POST /api/conversation/suggestions/{id}/open`).
     * The server seeds the item's Pane into the thread; 409 `already_resolved`
     * and 404 mean the card is gone, so the bell refreshes and drops it.
     */
    override suspend fun openSuggestion(suggestionId: String) {
        requireDeviceToken()
        val request = Request.Builder()
            .url("$baseUrl/api/conversation/suggestions/$suggestionId/open")
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "application/json")
            .post(EMPTY_BODY)
            .build()
        withContext(ioDispatcher) {
            client.newCall(request).execute().use { response ->
                val body = response.body?.string().orEmpty()
                when {
                    response.isSuccessful -> Unit

                    response.code == 409 || response.code == 404 ->
                        throw ConversationConflictException(
                            "That item is no longer open: $body",
                        )

                    else -> throw ConversationException(
                        "Opening that item failed (${response.code}): $body",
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

        /**
         * How long the turn stream may go quiet between reads before the
         * connection is considered dead. See [streamClient] for why this is far
         * above OkHttp's 10s default.
         */
        private const val STREAM_READ_TIMEOUT_SECONDS = 120L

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

        /**
         * Read the transcript out of a `GET /api/conversation` body. Rows missing
         * an id or content are skipped quietly — one bad message must not blank
         * the thread. Actions keep their wire order and default to quiet when a
         * field is absent.
         */
        internal fun parseThread(body: JSONObject): List<ChatMessage> {
            val array = body.optJSONArray("messages") ?: JSONArray()
            val messages = ArrayList<ChatMessage>(array.length())
            for (i in 0 until array.length()) {
                val row = array.optJSONObject(i) ?: continue
                val id = row.optString("id")
                if (id.isEmpty()) continue
                val role = when (row.optString("role")) {
                    "user" -> ChatMessage.Role.User
                    "assistant" -> ChatMessage.Role.Assistant
                    else -> continue
                }
                messages.add(
                    ChatMessage(
                        id = id,
                        role = role,
                        text = row.optString("content"),
                        actions = parseActions(row.optJSONArray("actions")),
                        viewComponents = parseViewComponents(row.optJSONArray("view_references")),
                        createdAt = TranscriptFormat.parseCreatedAt(
                            if (row.isNull("created_at")) null else row.optString("created_at"),
                        ),
                    ),
                )
            }
            return messages
        }

        private fun parseActions(array: JSONArray?): List<ConversationAction> {
            if (array == null) return emptyList()
            val actions = ArrayList<ConversationAction>(array.length())
            for (i in 0 until array.length()) {
                val row = array.optJSONObject(i) ?: continue
                ConversationAction.fromJson(row)?.let(actions::add)
            }
            return actions
        }

        /**
         * Read a message's View Components from its persisted `view_references`.
         * Rows missing a component id are skipped quietly; a message with no
         * references (or an older server that omits the field) yields an empty
         * list rather than failing.
         */
        private fun parseViewComponents(array: JSONArray?): List<ViewComponent> {
            if (array == null) return emptyList()
            val views = ArrayList<ViewComponent>(array.length())
            for (i in 0 until array.length()) {
                val row = array.optJSONObject(i) ?: continue
                ViewComponent.fromJson(row)?.let(views::add)
            }
            return views
        }

        /**
         * Read an `InvokeActionResponse`. A staged write reports `pending` and
         * carries the confirmation as the first of `views`; an applied write
         * reports `executed`. Either way, the first parseable view travels back
         * so the caller can render it.
         */
        internal fun parseActionOutcome(body: JSONObject): ViewActionOutcome {
            val status = body.optString("status", "executed")
            val views = parseViewComponents(body.optJSONArray("views"))
            val id = body.optString("pending_action_id").takeIf { it.isNotEmpty() }
            return ViewActionOutcome(
                status = status,
                pendingActionId = id,
                confirmation = views.firstOrNull {
                    ViewComponentRouting.kindOf(it.componentId) == ComponentKind.Confirmation
                } ?: views.firstOrNull(),
            )
        }
    }
}

/** A turn that could not complete, with a message safe to show the user. */
open class ConversationException(message: String) : IOException(message)
