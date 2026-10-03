package com.jarvis.wellbeing

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Handles the Snooze/Cancel notification actions for Today slots. */
class TodayActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val pending = goAsync()
        Thread {
            try {
                val slotId = intent.getStringExtra(EXTRA_SLOT_ID)
                val prefs = context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
                when (intent.action) {
                    ACTION_SNOOZE -> TodayApi.snooze(prefs, slotId)
                    ACTION_CANCEL -> TodayApi.cancel(prefs, slotId)
                }
            } catch (_: Exception) {
                // A stale notification is harmless; the next Today refresh shows server state.
            } finally {
                pending.finish()
            }
        }.start()
    }

    companion object {
        const val ACTION_SNOOZE = "com.jarvis.wellbeing.SNOOZE_SLOT"
        const val ACTION_CANCEL = "com.jarvis.wellbeing.CANCEL_SLOT"
        const val EXTRA_SLOT_ID = "slot_id"
    }
}
