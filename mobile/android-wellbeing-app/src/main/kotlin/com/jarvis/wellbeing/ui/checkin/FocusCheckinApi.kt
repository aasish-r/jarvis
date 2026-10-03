package com.jarvis.wellbeing.ui.checkin

import java.io.IOException
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import org.json.JSONArray
import org.json.JSONObject

/**
 * Device-token client for the focus check-in (#131).
 *
 * The notification carries only the `slot_id`; the block the screen renders
 * comes from the Conversation's session-resolution seed (ADR-0029 lets the
 * device token call it), and the answer goes back through
 * `POST /api/conversation/turn` so it lands as a Conversation turn.
 */
interface FocusCheckinApi {
    /** Seed/fetch the session-resolution block for [slotId]. */
    suspend fun loadSlot(slotId: String): FocusCheckin.Slot

    /** Post the user's answer as a Conversation turn; consumes the SSE stream. */
    suspend fun postTurn(message: String)

    /** Snooze the slot's reminder by 10 minutes on the server. */
    suspend fun snooze(slotId: String)
}

/** A check-in call that could not complete, with a message safe to show. */
class FocusCheckinException(message: String) : IOException(message)

/**
 * Live implementation over OkHttp against the paired device token.
 */
class HttpFocusCheckinApi(
    private val baseUrl: String,
    private val deviceToken: String,
    httpClient: OkHttpClient = OkHttpClient.Builder().build(),
) : FocusCheckinApi {

    override suspend fun loadSlot(slotId: String): FocusCheckin.Slot {
        val response = post("/api/conversation/session-resolution", JSONObject().put("slot_id", slotId))
        val views = response.optJSONArray("views") ?: JSONArray()
        val block = views.optJSONObject(0)?.optJSONObject("params")?.optJSONObject("block")
            ?: throw FocusCheckinException("This check-in isn't available right now.")
        return parseBlock(block)
    }

    override suspend fun postTurn(message: String) {
        val request = authorizedRequest("/api/conversation/turn")
            .header("Accept", "text/event-stream")
            .post(JSONObject().put("message", message).toString().toRequestBody(JSON_MEDIA_TYPE))
            .build()
        // Read the SSE stream to completion: the server persists the turn
        // after the stream finishes, so closing early would drop the answer.
        execute(request).use { response ->
            response.body?.source()?.use { source ->
                while (source.readUtf8Line() != null) {
                    // Discard frames; the check-in only needs the turn persisted.
                }
            }
        }
    }

    override suspend fun snooze(slotId: String) {
        execute(
            authorizedRequest("/api/planner/device/slots/$slotId/snooze")
                .post("{}".toRequestBody(JSON_MEDIA_TYPE))
                .build(),
        ).close()
    }

    /** Map the session-resolution block payload onto the screen's [FocusCheckin.Slot]. */
    private fun parseBlock(block: JSONObject): FocusCheckin.Slot {
        val tasks = ArrayList<FocusCheckin.Task>()
        block.optJSONArray("tasks")?.let { array ->
            for (i in 0 until array.length()) {
                val task = array.optJSONObject(i) ?: continue
                tasks += FocusCheckin.Task(
                    id = task.optString("id"),
                    title = task.optString("title"),
                )
            }
        }
        return FocusCheckin.Slot(
            id = block.optString("id"),
            title = block.optString("title", "Focus session"),
            startsAt = block.optString("starts_at").ifEmpty { null },
            endsAt = block.optString("ends_at").ifEmpty { null },
            tasks = tasks,
            suggestion = block.optString("notes").ifEmpty { null },
        )
    }

    private fun post(path: String, body: JSONObject): JSONObject {
        val request = authorizedRequest(path)
            .post(body.toString().toRequestBody(JSON_MEDIA_TYPE))
            .build()
        execute(request).use { response ->
            val text = response.body?.string().orEmpty()
            return if (text.isEmpty()) JSONObject() else JSONObject(text)
        }
    }

    private fun authorizedRequest(path: String): Request.Builder {
        if (deviceToken.isBlank()) {
            throw FocusCheckinException("Pair the device first")
        }
        return Request.Builder()
            .url("$baseUrl$path")
            .header("Authorization", "Bearer $deviceToken")
            .header("Content-Type", "application/json; charset=utf-8")
    }

    private fun execute(request: Request): Response {
        val response = try {
            client.newCall(request).execute()
        } catch (io: IOException) {
            throw FocusCheckinException(io.message ?: "Check-in failed")
        }
        if (!response.isSuccessful) {
            val detail = response.body?.string().orEmpty()
            response.close()
            throw FocusCheckinException("Check-in failed (${response.code}): $detail")
        }
        return response
    }

    private val client = httpClient

    companion object {
        private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()
    }
}
