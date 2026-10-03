package com.jarvis.wellbeing

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.jarvis.wellbeing.ui.JarvisApp
import com.jarvis.wellbeing.ui.checkin.FocusCheckinScreen
import com.jarvis.wellbeing.ui.theme.JarvisTheme

/**
 * The app's single launcher entry point. Hosts the Compose 3-tab shell.
 *
 * A `focus_checkin` notification (#131) deep-links straight into the
 * full-screen check-in instead of the shell, so the tap lands on one purpose
 * with no tab chrome. Closing returns to the shell.
 *
 * Pairing, usage-access and Health Connect UI arrive in #126/#128/#129; the
 * background sync engine lives in [WellbeingSync] and is preserved across the
 * Java -> Kotlin transition (#135).
 */
class MainActivity : ComponentActivity() {

    /** The slot a focus check-in should show, or null for the shell. */
    private var focusSlot by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        val prefs = getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)
        WellbeingSync.scheduleAutoSyncIfReady(this, prefs)

        focusSlot = focusCheckinSlot(intent)

        setContent {
            JarvisTheme {
                val slot = focusSlot
                if (slot != null) {
                    FocusCheckinScreen(
                        slotId = slot,
                        onClose = { focusSlot = null },
                    )
                } else {
                    JarvisApp()
                }
            }
        }
    }

    /**
     * A warm notification tap with `FLAG_ACTIVITY_SINGLE_TOP` reuses this
     * instance; re-route to the new check-in rather than leaving the shell up.
     */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        focusCheckinSlot(intent)?.let { focusSlot = it }
    }

    /** The `slot_id` of a focus_checkin launch intent, or null for the shell. */
    private fun focusCheckinSlot(intent: Intent?): String? {
        if (intent == null) return null
        val type = intent.getStringExtra(EXTRA_NOTIFICATION_TYPE)
        if (type != NotificationAction.Type.FOCUS_CHECKIN.name) return null
        return intent.getStringExtra(TodayActionReceiver.EXTRA_SLOT_ID)?.takeIf { it.isNotEmpty() }
    }

    companion object {
        const val EXTRA_NOTIFICATION_TYPE = "notification_type"
    }
}
