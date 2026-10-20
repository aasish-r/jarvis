package com.jarvis.wellbeing.data.coaching

import android.content.SharedPreferences
import org.json.JSONObject

/**
 * The last successful coaching snapshot, kept read-only on the device so a
 * Today tab opened offline can show the same local day's coaching with a quiet
 * note (design record §4, ADR-0031).
 *
 * It is a snapshot, not a cache of intent: nothing is ever written back to the
 * server from it, and [todayCoachingState] refuses a snapshot from another day.
 */
class CoachingSnapshotStore(
    private val prefs: SharedPreferences,
) {
    fun read(): CoachingTodaySnapshot? {
        val raw = prefs.getString(KEY, null) ?: return null
        return runCatching { CoachingTodaySnapshot.parse(JSONObject(raw)) }.getOrNull()
    }

    fun write(snapshot: CoachingTodaySnapshot) {
        prefs.edit().putString(KEY, snapshot.toJson().toString()).apply()
    }

    fun clear() {
        prefs.edit().remove(KEY).apply()
    }

    companion object {
        internal const val KEY = "coaching_today_snapshot"
    }
}
