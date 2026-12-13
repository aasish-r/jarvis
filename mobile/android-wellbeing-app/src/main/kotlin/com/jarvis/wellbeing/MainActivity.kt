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
import com.jarvis.wellbeing.ui.FocusPauseSetupScreen
import com.jarvis.wellbeing.ui.JarvisApp
import com.jarvis.wellbeing.ui.checkin.FocusCheckinScreen
import com.jarvis.wellbeing.ui.SeedRequest
import com.jarvis.wellbeing.ui.nav.JarvisTab
import com.jarvis.wellbeing.ui.nav.TabRequest
import com.jarvis.wellbeing.ui.theme.JarvisTheme

/**
 * The app's single launcher entry point. Hosts the Compose 3-tab shell.
 *
 * Notification taps deep-link through here (#139):
 * - `focus_checkin` opens the full-screen check-in (#131) instead of the shell.
 * - `slot_lead` / `slot_start` open the Home tab (planner slots).
 * - `task_due` / `task_reminder` open the Home tab (tasks).
 * - a tap while the app is open switches tab too (#577 AC14).
 * - everything else falls through to the shell's default tab.
 *
 * [ACTION_FOCUS_PAUSE_SETUP] opens the pause's plain rationale screen (#557),
 * which asks for Usage access and Display over other apps. Opening and leaving
 * the app wake [FocusPauseScheduler], so the pause context is fresh and the
 * watcher starts when a focus window is running.
 *
 * Pairing, usage-access and Health Connect UI arrive in #126/#128/#129; the
 * background sync engine lives in [WellbeingSync] and is preserved across the
 * Java -> Kotlin transition (#135).
 */
class MainActivity : ComponentActivity() {

    /** The slot a focus check-in should show, or null for the shell. */
    private var focusSlot by mutableStateOf<String?>(null)

    /** The tab a notification tap asked for; a new value per tap (AC14). */
    private var tabRequest by mutableStateOf<TabRequest?>(null)

    /**
     * The check-back or Money suggestion a notification tap should open in Chat
     * (#190, #536). The seed route takes the suggestion's id.
     */
    private var seed by mutableStateOf<SeedRequest?>(null)

    private var routeSerial = 0L

    private fun requestTab(tab: JarvisTab) {
        tabRequest = TabRequest(tab, ++routeSerial)
    }

    /** The pause rationale screen is up (#557). */
    private var pauseSetup by mutableStateOf(false)
    private var usageGranted by mutableStateOf(false)
    private var overlayGranted by mutableStateOf(false)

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
                if (pauseSetup) {
                    FocusPauseSetupScreen(
                        usageGranted = usageGranted,
                        overlayGranted = overlayGranted,
                        onAllowUsage = {
                            runCatching { startActivity(FocusPauseScheduler.usageSettingsIntent()) }
                        },
                        onAllowOverlay = {
                            runCatching {
                                startActivity(FocusPauseScheduler.overlaySettingsIntent(this))
                            }
                        },
                        onClose = { pauseSetup = false },
                    )
                } else if (slot != null) {
                    FocusCheckinScreen(
                        slotId = slot,
                        onClose = { focusSlot = null },
                    )
                } else {
                    JarvisApp(
                        tabRequest = tabRequest,
                        seed = seed,
                        onSeedHandled = { seed = null },
                    )
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        usageGranted = WellbeingSync.hasUsageAccess(this)
        overlayGranted = FocusPauseScheduler.overlayGranted(this)
        FocusPauseScheduler.wake(this)
    }

    override fun onStop() {
        // Leaving the app is one of the moments Android lets the watcher start.
        FocusPauseScheduler.wake(this)
        super.onStop()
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
        if (intent?.action == ACTION_FOCUS_PAUSE_SETUP) {
            focusSlot = null
            pauseSetup = true
            return
        }
        if (intent?.getStringExtra(JarvisMessagingService.EXTRA_DESTINATION) != null) {
            pauseSetup = false
        }
        when (routeDestination(intent)) {
            NotificationAction.Destination.FOCUS_CHECKIN ->
                focusCheckinSlot(intent)?.let { focusSlot = it }

            NotificationAction.Destination.TODAY -> {
                focusSlot = null
                requestTab(JarvisTab.Home)
            }

            NotificationAction.Destination.CHAT -> {
                focusSlot = null
                requestTab(JarvisTab.Jarvis)
            }

            NotificationAction.Destination.COACHING_CHECK_BACK -> {
                // One destination only: Chat with the seeded question (#190).
                focusSlot = null
                requestTab(JarvisTab.Jarvis)
                seed = intent
                    ?.getStringExtra(EXTRA_CHECK_BACK_ID)
                    ?.takeIf { it.isNotEmpty() }
                    ?.let { SeedRequest(it, opensSuggestion = false, serial = routeSerial) }
            }

            NotificationAction.Destination.OPEN_SUGGESTION -> {
                // Chat with the suggestion opened via the open route (#536).
                focusSlot = null
                requestTab(JarvisTab.Jarvis)
                seed = NotificationAction.suggestionIdFromUrl(
                    intent?.getStringExtra(JarvisMessagingService.EXTRA_DEEP_LINK),
                )?.let { SeedRequest(it, opensSuggestion = true, serial = routeSerial) }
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

        /** Opens the pause-during-focus rationale screen (#557). */
        const val ACTION_FOCUS_PAUSE_SETUP = "com.jarvis.wellbeing.action.FOCUS_PAUSE_SETUP"
    }
}
