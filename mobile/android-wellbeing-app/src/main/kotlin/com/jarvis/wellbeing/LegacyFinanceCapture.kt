package com.jarvis.wellbeing

import android.content.SharedPreferences

/**
 * Phone and SMS finance capture was removed (#351). Devices upgraded from a
 * build that had it still hold the raw bank-alert queue and the opt-in and
 * backfill cursors in the wellbeing prefs; this wipes them. Removing an absent
 * key is a no-op, so it is safe to run on every launch.
 */
object LegacyFinanceCapture {
    val KEYS = listOf(
        "finance_sms_opt_in",
        "finance_capture_queue",
        "finance_capture_last_upload_ms",
        "finance_capture_last_upload_count",
        "finance_capture_last_error",
        "finance_sms_backfill_last_at_v2",
        "finance_sms_backfill_cutoff_ms_v2",
    )

    fun purge(prefs: SharedPreferences) {
        if (KEYS.none(prefs::contains)) return
        prefs.edit().apply { KEYS.forEach(::remove) }.apply()
    }
}
