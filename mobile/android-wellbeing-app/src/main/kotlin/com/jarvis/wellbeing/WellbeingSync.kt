package com.jarvis.wellbeing

import android.app.AppOpsManager
import android.app.job.JobInfo
import android.app.job.JobScheduler
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.ComponentName
import android.content.Context
import android.content.SharedPreferences
import android.os.Process
import android.text.TextUtils
import android.util.Log
import java.io.BufferedReader
import java.io.BufferedWriter
import java.io.IOException
import java.io.InputStream
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.nio.charset.StandardCharsets
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * Background wellbeing sync extracted from the retired Java MainActivity so the
 * sync job and Health Connect upload path keep working. Owns no UI.
 */
object WellbeingSync {
    const val TAG = "JarvisWellbeing"
    const val PREFS_NAME = "jarvis_wellbeing"
    const val PREF_SERVER_URL = "server_url"
    const val PREF_DEVICE_TOKEN = "device_token"
    const val PREF_LAST_SYNC_MS = "last_sync_ms"
    const val LOOKBACK_MS: Long = 60L * 60L * 1000L
    const val AUTO_SYNC_INTERVAL_MS: Long = 15L * 60L * 1000L
    const val AUTO_SYNC_JOB_ID = 15015
    const val DEFAULT_SERVER_URL = "https://jarvis-assist.help"

    class UsageEvent(
        val packageName: String,
        val eventType: Int,
        val timestampMs: Long,
    ) {
        companion object {
            const val TYPE_FOREGROUND = 1
            const val TYPE_BACKGROUND = 2
        }
    }

    fun scheduleAutoSyncIfReady(context: Context, prefs: SharedPreferences) {
        if (TextUtils.isEmpty(prefs.getString(PREF_DEVICE_TOKEN, ""))) {
            return
        }
        val scheduler = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as? JobScheduler
            ?: return
        val serviceName = ComponentName(context, WellbeingSyncJobService::class.java)
        val jobInfo = JobInfo.Builder(AUTO_SYNC_JOB_ID, serviceName)
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setPersisted(true)
            .setPeriodic(AUTO_SYNC_INTERVAL_MS)
            .build()
        val result = scheduler.schedule(jobInfo)
        if (result == JobScheduler.RESULT_FAILURE) {
            Log.w(TAG, "Failed to schedule auto sync job")
        }
    }

    @Throws(Exception::class)
    fun performSync(context: Context, serverUrlOverride: String?): SyncOutcome {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val token = prefs.getString(PREF_DEVICE_TOKEN, "").orEmpty()
        if (TextUtils.isEmpty(token)) {
            return SyncOutcome.noOp("Pair the device first")
        }
        if (!hasUsageAccess(context)) {
            return SyncOutcome.noOp("Grant usage access first")
        }

        val serverUrl = normalizeServerUrl(
            if (TextUtils.isEmpty(serverUrlOverride)) {
                prefs.getString(PREF_SERVER_URL, DEFAULT_SERVER_URL)
            } else {
                serverUrlOverride
            },
        )

        val endMs = System.currentTimeMillis()
        var startMs = prefs.getLong(PREF_LAST_SYNC_MS, endMs - LOOKBACK_MS)
        if (startMs > endMs) {
            startMs = endMs - LOOKBACK_MS
        }

        val events = collectUsageEvents(context, startMs, endMs)
        val payload = UsageEventMapper.toWellbeingPayload(events)
        if (events.isEmpty()) {
            prefs.edit().putLong(PREF_LAST_SYNC_MS, endMs).apply()
            return SyncOutcome.noOp("No new events")
        }

        val response = postJson(serverUrl + "/api/wellbeing/events", payload, token)
        if (response.code == HttpURLConnection.HTTP_ACCEPTED) {
            prefs.edit().putLong(PREF_LAST_SYNC_MS, endMs).apply()
            return SyncOutcome.ok("Synced ${events.size} events")
        }
        if (response.code == HttpURLConnection.HTTP_UNAUTHORIZED) {
            return SyncOutcome.noOp("Device token revoked. Re-pair in Settings.")
        }
        return SyncOutcome.noOp("Sync failed: HTTP ${response.code}")
    }

    private fun collectUsageEvents(context: Context, startMs: Long, endMs: Long): List<UsageEvent> {
        val events = ArrayList<UsageEvent>()
        val manager = context.getSystemService(Context.USAGE_STATS_SERVICE) as? UsageStatsManager
            ?: return events

        val usageEvents = manager.queryEvents(startMs, endMs)
        val event = UsageEvents.Event()
        while (usageEvents.hasNextEvent()) {
            usageEvents.getNextEvent(event)
            val eventType = event.eventType
            if (eventType != UsageEvents.Event.MOVE_TO_FOREGROUND &&
                eventType != UsageEvents.Event.MOVE_TO_BACKGROUND
            ) {
                continue
            }
            val packageName = event.packageName
            if (UsageEventMapper.isSystemPackage(packageName)) {
                continue
            }
            val mappedType = if (eventType == UsageEvents.Event.MOVE_TO_FOREGROUND) {
                UsageEvent.TYPE_FOREGROUND
            } else {
                UsageEvent.TYPE_BACKGROUND
            }
            events.add(UsageEvent(packageName, mappedType, event.timeStamp))
        }
        return events
    }

    fun hasUsageAccess(context: Context): Boolean {
        val appOps = context.getSystemService(Context.APP_OPS_SERVICE) as? AppOpsManager
            ?: return false
        val mode = appOps.checkOpNoThrow(
            AppOpsManager.OPSTR_GET_USAGE_STATS,
            Process.myUid(),
            context.packageName,
        )
        return mode == AppOpsManager.MODE_ALLOWED
    }

    @Throws(IOException::class)
    fun postJson(targetUrl: String, json: String, bearerToken: String?): HttpResponse {
        val connection = URL(targetUrl).openConnection() as HttpURLConnection
        connection.connectTimeout = 30000
        connection.readTimeout = 30000
        connection.requestMethod = "POST"
        connection.doOutput = true
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        if (!TextUtils.isEmpty(bearerToken)) {
            connection.setRequestProperty("Authorization", "Bearer $bearerToken")
        }

        val writer = BufferedWriter(
            OutputStreamWriter(connection.outputStream, StandardCharsets.UTF_8),
        )
        try {
            writer.write(json)
            writer.flush()
        } finally {
            writer.close()
        }

        val code = connection.responseCode
        val body = readBody(if (code >= 400) connection.errorStream else connection.inputStream)
        connection.disconnect()
        return HttpResponse(code, body)
    }

    @Throws(IOException::class)
    private fun readBody(stream: InputStream?): String {
        if (stream == null) {
            return ""
        }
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

    fun normalizeServerUrl(raw: String?): String {
        var value = raw?.trim().orEmpty()
        while (value.endsWith("/")) {
            value = value.substring(0, value.length - 1)
        }
        return if (value.isEmpty()) DEFAULT_SERVER_URL else value
    }

    class HttpResponse(val code: Int, val body: String)

    class SyncOutcome private constructor(val synced: Boolean, val message: String) {
        companion object {
            fun ok(message: String): SyncOutcome = SyncOutcome(true, message)

            fun noOp(message: String): SyncOutcome = SyncOutcome(false, message)
        }
    }

    object UsageEventMapper {
        fun toWellbeingPayload(events: List<UsageEvent>): String {
            val out = StringBuilder()
            out.append("{\"platform\":\"android\",\"events\":[")
            var first = true
            for (event in events) {
                if (isSystemPackage(event.packageName)) {
                    continue
                }
                if (!first) {
                    out.append(',')
                }
                first = false
                out.append('{')
                out.append("\"event_type\":\"").append(mapEventType(event.eventType)).append("\",")
                out.append("\"app_package\":\"").append(escapeJson(event.packageName)).append("\",")
                out.append("\"occurred_at\":\"").append(formatIsoUtc(event.timestampMs)).append("\"")
                out.append('}')
            }
            out.append("]}")
            return out.toString()
        }

        fun isSystemPackage(packageName: String?): Boolean {
            if (packageName == null) {
                return true
            }
            return packageName == "android" ||
                packageName.startsWith("android.") ||
                packageName.startsWith("com.android.") ||
                packageName == "com.android.systemui" ||
                packageName == "com.google.android.apps.nexuslauncher" ||
                packageName.startsWith("com.google.android.launcher") ||
                packageName.startsWith("com.sec.android.app.launcher") ||
                packageName.startsWith("com.miui.home") ||
                packageName.startsWith("com.google.android.googlequicksearchbox")
        }

        private fun mapEventType(eventType: Int): String =
            if (eventType == UsageEvent.TYPE_BACKGROUND) "app_blurred" else "app_focused"

        private fun formatIsoUtc(timestampMs: Long): String {
            val format = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US)
            format.timeZone = TimeZone.getTimeZone("UTC")
            return format.format(Date(timestampMs))
        }

        private fun escapeJson(value: String): String {
            val out = StringBuilder()
            for (element in value) {
                when (element) {
                    '\\' -> out.append("\\\\")
                    '"' -> out.append("\\\"")
                    '\b' -> out.append("\\b")
                    '\u000C' -> out.append("\\f")
                    '\n' -> out.append("\\n")
                    '\r' -> out.append("\\r")
                    '\t' -> out.append("\\t")
                    else ->
                        if (element < '\u0020') {
                            out.append(String.format(Locale.US, "\\u%04x", element.code))
                        } else {
                            out.append(element)
                        }
                }
            }
            return out.toString()
        }
    }
}
