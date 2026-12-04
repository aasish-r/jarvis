package com.jarvis.wellbeing

import android.content.SharedPreferences
import java.io.IOException
import java.util.concurrent.TimeUnit
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

/**
 * Device-token client for the pause during focus (#557).
 *
 * - `GET /api/mental/pause/context`: the running focus window, today's windows,
 *   this week's change, up to three shortcuts and which tracked apps pause.
 *   The phone caches it and decides offline.
 * - `POST /api/mental/pause`: what the owner chose at a pause. An answer comes
 *   back with Jarvis's reply and the theme it joined.
 *
 * Calls block; run them off the main thread.
 */
interface FocusPauseApi {
    /** The raw context body, cached as-is by [FocusPause.Store]. */
    @Throws(IOException::class)
    fun fetchContext(): String

    @Throws(IOException::class)
    fun record(outcome: FocusPause.Outcome): FocusPause.Recorded

    companion object {
        /** The paired device's client, or null when this phone is not paired. */
        fun fromPrefs(prefs: SharedPreferences): FocusPauseApi? {
            val token = prefs.getString(WellbeingSync.PREF_DEVICE_TOKEN, "").orEmpty()
            if (token.isBlank()) return null
            val serverUrl = WellbeingSync.normalizeServerUrl(
                prefs.getString(WellbeingSync.PREF_SERVER_URL, WellbeingSync.DEFAULT_SERVER_URL),
            )
            return HttpFocusPauseApi(serverUrl, token)
        }
    }
}

class HttpFocusPauseApi(
    private val baseUrl: String,
    private val deviceToken: String,
    private val client: OkHttpClient = defaultClient,
) : FocusPauseApi {

    override fun fetchContext(): String {
        val request = authorized("/api/mental/pause/context").get().build()
        return execute(request)
    }

    override fun record(outcome: FocusPause.Outcome): FocusPause.Recorded {
        val request = authorized("/api/mental/pause")
            .post(FocusPause.requestJson(outcome).toRequestBody(JSON))
            .build()
        return FocusPause.parseRecorded(execute(request))
    }

    private fun authorized(path: String): Request.Builder =
        Request.Builder()
            .url(baseUrl + path)
            .header("Authorization", "Bearer $deviceToken")
            .header("Accept", "application/json")

    private fun execute(request: Request): String {
        client.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw TodayApi.HttpStatusException(response.code, body)
            }
            return body
        }
    }

    companion object {
        private val JSON = "application/json; charset=utf-8".toMediaType()

        /**
         * Short timeouts: the context refresh is background work, and an answer
         * waits on one model call. If that is slow the pause shows no reply
         * line and the app still opens; the server keeps the record.
         */
        private val defaultClient: OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(12, TimeUnit.SECONDS)
            .writeTimeout(5, TimeUnit.SECONDS)
            .build()
    }
}
