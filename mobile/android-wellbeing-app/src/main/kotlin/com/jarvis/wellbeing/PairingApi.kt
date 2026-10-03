package com.jarvis.wellbeing

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONObject

/**
 * Device pairing client for `POST /api/wellbeing/exchange`.
 *
 * The endpoint is unauthenticated — the one-time code authorises it — and
 * returns the long-lived device token, which is stored in
 * `SharedPreferences("jarvis_wellbeing")` alongside the server URL (ADR-0029).
 * Android-free rules live in [Pairing] so they stay unit-testable.
 */
object PairingApi {
    const val DEVICE_NAME = "Jarvis Android"

    /** POSTs the pairing code and persists the returned token + server URL. */
    @Throws(Exception::class)
    fun pair(context: Context, serverUrl: String, code: String): Pairing.Outcome {
        val normalized = WellbeingSync.normalizeServerUrl(serverUrl)
        val prefs = prefs(context)
        // Persist the URL up front so it survives a failed exchange, matching
        // the retired single-activity flow.
        prefs.edit().putString(WellbeingSync.PREF_SERVER_URL, normalized).apply()
        val trimmed = code.trim()
        if (!Pairing.isValidCode(trimmed)) {
            return Pairing.Outcome.failure("Enter a 6-character pairing code.")
        }
        val body = JSONObject()
        body.put("code", trimmed)
        body.put("device_name", DEVICE_NAME)
        val response = WellbeingSync.postJson(
            "$normalized/api/wellbeing/exchange", body.toString(), null,
        )
        if (response.code != 200) {
            throw java.io.IOException("HTTP ${response.code}: ${response.body}")
        }
        val token = JSONObject(response.body).getString("token")
        prefs.edit().putString(WellbeingSync.PREF_DEVICE_TOKEN, token).apply()
        return Pairing.Outcome.success(token)
    }

    /** Clears the stored device token; already-imported Jarvis history remains. */
    fun unpair(context: Context) {
        prefs(context).edit().remove(WellbeingSync.PREF_DEVICE_TOKEN).apply()
    }

    fun prefs(context: Context): SharedPreferences =
        context.getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)

    fun storedToken(prefs: SharedPreferences): String =
        prefs.getString(WellbeingSync.PREF_DEVICE_TOKEN, "").orEmpty()

    fun storedServerUrl(prefs: SharedPreferences): String =
        prefs.getString(WellbeingSync.PREF_SERVER_URL, WellbeingSync.DEFAULT_SERVER_URL)
            .orEmpty()
            .ifEmpty { WellbeingSync.DEFAULT_SERVER_URL }
}
