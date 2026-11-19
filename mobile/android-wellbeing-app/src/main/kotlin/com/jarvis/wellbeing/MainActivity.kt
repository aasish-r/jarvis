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
import com.jarvis.wellbeing.ui.nav.JarvisTab
import com.jarvis.wellbeing.ui.theme.JarvisTheme

/**
 * The app's single launcher entry point. Hosts the Compose 3-tab shell.
 *
 * Notification taps deep-link through here (#139):
 * - `focus_checkin` opens the full-screen check-in (#131) instead of the shell.
 * - `slot_lead` / `slot_start` open the Today tab (planner slots).
 * - `task_due` / `task_reminder` open the Today tab (tasks).
 * - everything else falls through to the shell's default tab.
 *
 * Pairing, usage-access and Health Connect UI arrive in #126/#128/#129; the
 * background sync engine lives in [WellbeingSync] and is preserved across the
 * Java -> Kotlin transition (#135).
 */
class MainActivity : ComponentActivity() {

    /** The slot a focus check-in should show, or null for the shell. */
    private var focusSlot by mutableStateOf<String?>(null)

    /** The tab the shell should open on, seeded by a notification deep-link. */
    private var initialTab by mutableStateOf<JarvisTab?>(null)

    /**
     * The check-back a notification tap should open (#190). The seed route takes
     * the bell suggestion's id, so that is what the extra carries.
     */
    private var seedCheckBackId by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        val prefs = getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)
        LegacyFinanceCapture.purge(prefs)
        WellbeingSync.scheduleAutoSyncIfReady(this, prefs)

        applyRoute(intent)

        setContent {
            JarvisTheme {
                val slot = focusSlot
                if (slot != null) {
                    FocusCheckinScreen(
                        slotId = slot,
                        onClose = { focusSlot = null },
                    )
                } else {
                    JarvisApp(
                        initialTab = initialTab,
                        seedCheckBackId = seedCheckBackId,
                        onSeedHandled = { seedCheckBackId = null },
                    )
                }
            }
        }
    }

    /**
     * A warm notification tap with `FLAG_ACTIVITY_SINGLE_TOP` reuses this
     * instance; re-route to the new destination rather than leaving the shell up.
     */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        applyRoute(intent)
    }

    private fun applyRoute(intent: Intent?) {
        when (routeDestination(intent)) {
            NotificationAction.Destination.FOCUS_CHECKIN ->
                focusCheckinSlot(intent)?.let { focusSlot = it }

            NotificationAction.Destination.TODAY -> {
                focusSlot = null
                initialTab = JarvisTab.Today
            }

            NotificationAction.Destination.CHAT -> {
                focusSlot = null
                initialTab = JarvisTab.Chat
            }

            NotificationAction.Destination.COACHING_CHECK_BACK -> {
                // One destination only: Chat with the seeded question (#190).
                focusSlot = null
                initialTab = JarvisTab.Chat
                seedCheckBackId = intent
                    ?.getStringExtra(EXTRA_CHECK_BACK_ID)
                    ?.takeIf { it.isNotEmpty() }
            }

            NotificationAction.Destination.OPEN_SUGGESTION -> {
                // Chat with the suggestion opened via the open route (#536).
                focusSlot = null
                initialTab = JarvisTab.Chat
                seedCheckBackId = NotificationAction.suggestionIdFromUrl(
                    intent?.getStringExtra(JarvisMessagingService.EXTRA_DEEP_LINK),
                )
            }
        }
    }

    private fun routeDestination(intent: Intent?): NotificationAction.Destination =
        NotificationAction.routeDestination(
            destinationExtra = intent?.getStringExtra(JarvisMessagingService.EXTRA_DESTINATION),
            typeExtra = intent?.getStringExtra(EXTRA_NOTIFICATION_TYPE),
        )

    /** The `slot_id` of a focus_checkin launch intent, or null for the shell. */
    private fun focusCheckinSlot(intent: Intent?): String? {
        if (intent == null) return null
        val type = intent.getStringExtra(EXTRA_NOTIFICATION_TYPE)
        if (type != NotificationAction.Type.FOCUS_CHECKIN.name) return null
        return intent.getStringExtra(TodayActionReceiver.EXTRA_SLOT_ID)?.takeIf { it.isNotEmpty() }
    }

    companion object {
        const val EXTRA_NOTIFICATION_TYPE = "notification_type"

        /** The check-back suggestion id a coaching tap should seed (#190). */
        const val EXTRA_CHECK_BACK_ID = "check_back_id"
    }
}
