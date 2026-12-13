package com.jarvis.wellbeing

import android.content.SharedPreferences
import android.text.TextUtils
import org.json.JSONObject
import java.io.BufferedReader
import java.io.BufferedWriter
import java.io.IOException
import java.io.InputStream
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.StandardCharsets

/** Thin device-token client for the Today planner endpoints. */
object TodayApi {
    class HttpStatusException(val statusCode: Int, response: String) :
        IOException("HTTP $statusCode: $response")

    @Throws(IOException::class)
    fun getToday(prefs: SharedPreferences): String =
        request(prefs, "GET", "/api/planner/device/today", null)

    /** Tasks due today, each carrying its life area (#141). */
    @Throws(IOException::class)
    fun getTasks(prefs: SharedPreferences): String =
        request(prefs, "GET", "/api/planner/device/tasks", null)

    /** Views added to Home on the web (screens 2+), each with its summary card (#577 AC6). */
    @Throws(IOException::class)
    fun getHomeScreens(prefs: SharedPreferences): String =
        request(prefs, "GET", "/api/settings/home-screens", null)

    @Throws(IOException::class)
    fun snooze(prefs: SharedPreferences, slotId: String?): String =
        request(prefs, "POST", "/api/planner/device/slots/$slotId/snooze", "{}")

    @Throws(IOException::class)
    fun cancel(prefs: SharedPreferences, slotId: String?): String =
        request(prefs, "POST", "/api/planner/device/slots/$slotId/cancel", "{}")

    /**
     * Mark a focus/task slot done via the device route (#141).
     *
     * Unlike the Conversation action invoker this replaces, the route writes no
     * Conversation message — completing from Today stays out of the transcript.
     */
    @Throws(IOException::class)
    fun complete(prefs: SharedPreferences, slotId: String?): String =
        request(prefs, "POST", "/api/planner/device/slots/$slotId/complete", "{}")

    /**
     * Create a task from the Today tab's "+ Add task" (#141).
     *
     * [body] is the `POST /device/tasks` JSON: at minimum `{"title": "..."}`,
     * optionally with `life_area`, `due_date`, `priority`, `estimated_minutes`,
     * or `effort_category`.
     */
    @Throws(IOException::class)
    fun createTask(prefs: SharedPreferences, body: String): String =
        request(prefs, "POST", "/api/planner/device/tasks", body)

    /**
     * Log one quota completion for the device user's local today (#279).
     *
     * Network-only, like the other Today actions (ADR-0031 keeps the cache
     * read-only): there is no offline queue. The response is the recomputed
     * quota card, but the Today tab simply reloads the day to reconcile.
     */
    @Throws(IOException::class)
    fun logQuota(prefs: SharedPreferences, seriesId: String): String =
        request(prefs, "POST", quotaLogPath(seriesId), QUOTA_LOG_BODY)

    /** The device quota-log path, factored so a unit test can pin the wire. */
    internal fun quotaLogPath(seriesId: String): String =
        "/api/planner/device/quota/$seriesId/log"

    /** The log body: the day is always the server's local today, never sent. */
    internal const val QUOTA_LOG_BODY: String = "{}"

    // --- Home rows (#577): one task each, device token, no Conversation message ---

    /** The device path for one task write, factored so a unit test can pin the wire. */
    internal fun taskPath(taskId: String, verb: String? = null): String =
        "/api/tasks/${java.net.URLEncoder.encode(taskId, "UTF-8")}" + (verb?.let { "/$it" } ?: "")

    /** Home's list: the board's TODAY zone plus today's done rows (same rule as web Home). */
    @Throws(IOException::class)
    fun getHomeTasks(prefs: SharedPreferences): String =
        request(prefs, "GET", HOME_TASKS_PATH, null)

    internal const val HOME_TASKS_PATH: String = "/api/planner/device/home-tasks"

    @Throws(IOException::class)
    fun completeTask(prefs: SharedPreferences, taskId: String): String =
        request(prefs, "POST", taskPath(taskId, "complete"), "{}")

    /** Skip from the row's ⋯ menu; [restoreTask] undoes it. */
    @Throws(IOException::class)
    fun skipTask(prefs: SharedPreferences, taskId: String): String =
        request(prefs, "POST", taskPath(taskId, "skip"), "{}")

    /** Move later: the server's own default defer (no date sent). */
    @Throws(IOException::class)
    fun deferTask(prefs: SharedPreferences, taskId: String): String =
        request(prefs, "POST", taskPath(taskId, "defer"), "{}")

    /** Soft delete; the toast's Undo calls [restoreTask]. */
    @Throws(IOException::class)
    fun deleteTask(prefs: SharedPreferences, taskId: String): String =
        request(prefs, "DELETE", taskPath(taskId), null)

    /** Undo the phone's Delete or Skip: the task is open again. */
    @Throws(IOException::class)
    fun restoreTask(prefs: SharedPreferences, taskId: String): String =
        request(prefs, "POST", taskPath(taskId, "restore"), "{}")

    /** The running Focus session's one Finish (G5), from the header chip. */
    @Throws(IOException::class)
    fun finishFocus(prefs: SharedPreferences, slotId: String): String =
        request(
            prefs,
            "POST",
            "/api/planner/focus-sessions/${java.net.URLEncoder.encode(slotId, "UTF-8")}/finish",
            "{}",
        )

    /** The focus context the pause reads; its `running` drives the header chip. */
    @Throws(IOException::class)
    fun pauseContext(prefs: SharedPreferences): String =
        request(prefs, "GET", "/api/mental/pause/context", null)

    @Throws(IOException::class)
    fun feedback(prefs: SharedPreferences, slotId: String?, body: String): String =
        request(prefs, "POST", "/api/planner/device/slots/$slotId/feedback", body)

    @Throws(Exception::class)
    fun enrollFcm(prefs: SharedPreferences, token: String) {
        val body = JSONObject()
        body.put("kind", "fcm")
        body.put("token", token)
        body.put("platform", "android")
        request(prefs, "POST", "/api/notifications/device/enroll", body.toString())
    }

    @Throws(IOException::class)
    private fun request(
        prefs: SharedPreferences,
        method: String,
        path: String,
        body: String?,
    ): String {
        val serverUrl = prefs.getString("server_url", "https://jarvis-assist.help")
        val token = prefs.getString("device_token", "".orEmpty())
        if (TextUtils.isEmpty(token)) {
            throw IOException("Pair the device first")
        }
        val connection = URL(serverUrl + path).openConnection() as HttpURLConnection
        connection.connectTimeout = 30000
        connection.readTimeout = 30000
        connection.requestMethod = method
        connection.setRequestProperty("Authorization", "Bearer $token")
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        if (body != null) {
            connection.doOutput = true
            val writer = BufferedWriter(
                OutputStreamWriter(connection.outputStream, StandardCharsets.UTF_8),
            )
            try {
                writer.write(body)
            } finally {
                writer.close()
            }
        }
        val code = connection.responseCode
        val response = readBody(if (code >= 400) connection.errorStream else connection.inputStream)
        connection.disconnect()
        if (code >= 400) {
            throw HttpStatusException(code, response)
        }
        return response
    }

    @Throws(IOException::class)
    private fun readBody(stream: InputStream?): String {
        if (stream == null) return ""
        val reader = BufferedReader(InputStreamReader(stream, StandardCharsets.UTF_8))
        try {
            val out = StringBuilder()
            var line: String? = reader.readLine()
            while (line != null) {
                out.append(line)
                line = reader.readLine()
            }
            return out.toString()
        } finally {
            reader.close()
        }
    }
}
