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

    @Throws(IOException::class)
    fun snooze(prefs: SharedPreferences, slotId: String?): String =
        request(prefs, "POST", "/api/planner/device/slots/$slotId/snooze", "{}")

    @Throws(IOException::class)
    fun cancel(prefs: SharedPreferences, slotId: String?): String =
        request(prefs, "POST", "/api/planner/device/slots/$slotId/cancel", "{}")

    /**
     * Mark a focus/task slot done.
     *
     * A dedicated `/planner/device/slots/{id}/complete` route does not exist yet,
     * so this reuses the Conversation action invoker, which accepts a device
     * token (ADR-0029) and routes to the `planner.complete_slot` Capability
     * through the registered `planner.dayCalendar` View Component allowlist.
     */
    @Throws(IOException::class)
    fun complete(prefs: SharedPreferences, slotId: String?): String {
        val body = JSONObject()
            .put("component_id", "planner.dayCalendar")
            .put("action_id", "complete")
            .put("params", JSONObject().put("block_id", slotId))
        return request(prefs, "POST", "/api/conversation/actions/invoke", body.toString())
    }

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
