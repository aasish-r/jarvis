package com.jarvis.wellbeing.ui.more

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import com.jarvis.wellbeing.HealthConnectApi
import com.jarvis.wellbeing.HealthConnectStatus
import com.jarvis.wellbeing.MoreSettings
import com.jarvis.wellbeing.Pairing
import com.jarvis.wellbeing.PairingApi
import com.jarvis.wellbeing.WellbeingSync
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * State holder for the More tab. Keeps the pairing / Health Connect plumbing out
 * of the Composable so the screen stays a layout file; observable fields are
 * Compose state and blocking network work moves to [Dispatchers.IO].
 */
class MoreState internal constructor(
    private val context: Context,
    private val scope: CoroutineScope,
) {
    private val prefs = PairingApi.prefs(context)

    var paired by mutableStateOf(false)
        private set
    var serverUrl by mutableStateOf(WellbeingSync.DEFAULT_SERVER_URL)
        private set
    var deviceLabel by mutableStateOf("")
        private set
    var serverUrlInput by mutableStateOf(WellbeingSync.DEFAULT_SERVER_URL)
        private set
    var serverUrlField by mutableStateOf(false)
        private set
    var pairCode by mutableStateOf("")
        private set
    var message by mutableStateOf("")
        private set
    var busy by mutableStateOf(false)
        private set

    var healthSummary by mutableStateOf("")
        private set
    var healthGranted by mutableStateOf(false)
        private set
    var healthDisconnected by mutableStateOf(false)
        private set
    var canConnectHealthConnect by mutableStateOf(false)
        private set
    var canDisconnectHealthConnect by mutableStateOf(false)
        private set
    var canRequestBackgroundAccess by mutableStateOf(false)
        private set
    var canSyncNow by mutableStateOf(false)
        private set
    var healthMessage by mutableStateOf("")
        private set

    val notifications = mutableStateMapOf<MoreSettings.Notification, Boolean>()

    var versionName by mutableStateOf("")
        private set

    init {
        versionName = readVersionName()
        syncFromPrefs()
    }

    private fun readVersionName(): String = try {
        context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty()
    } catch (_: Exception) {
        ""
    }

    /** Re-reads every local preference into Compose state. */
    fun syncFromPrefs() {
        paired = PairingApi.storedToken(prefs).isNotEmpty()
        serverUrl = PairingApi.storedServerUrl(prefs)
        serverUrlInput = serverUrl
        serverUrlField = false
        deviceLabel = if (paired) android.os.Build.MODEL else ""
        for (setting in MoreSettings.Notification.entries) {
            notifications[setting] = prefs.getBoolean(setting.prefKey, setting.default)
        }
        refreshHealthConnect()
    }

    fun showServerUrlField() {
        serverUrlField = true
    }

    fun onServerUrlChange(value: String) {
        serverUrlInput = value
    }

    fun onPairCodeChange(value: String) {
        pairCode = value
    }

    /** Pairs on an IO thread; on success the Health Connect card refreshes too. */
    fun pair(code: String) {
        if (busy) return
        busy = true
        message = "Pairing…"
        scope.launch {
            val outcome = withContext(Dispatchers.IO) {
                try {
                    PairingApi.pair(context, serverUrlInput, code)
                } catch (e: Exception) {
                    Pairing.Outcome.failure(e.message ?: "Pairing failed")
                }
            }
            busy = false
            if (outcome.paired) {
                pairCode = ""
                WellbeingSync.scheduleAutoSyncIfReady(context, prefs)
            }
            syncFromPrefs()
            message = outcome.message
        }
    }

    fun unpair() {
        PairingApi.unpair(context)
        message = ""
        syncFromPrefs()
    }

    fun setNotification(setting: MoreSettings.Notification, enabled: Boolean) {
        notifications[setting] = enabled
        prefs.edit().putBoolean(setting.prefKey, enabled).apply()
    }

    // --- Health Connect -----------------------------------------------------

    fun refreshHealthConnect() {
        val available = HealthConnectApi.isAvailable(context)
        val disconnected = prefs.getBoolean(HealthConnectApi.PREF_DISCONNECTED, false)
        val granted = HealthConnectApi.hasReadPermissions(context)
        val backgroundFeature = HealthConnectApi.backgroundFeatureAvailable(context)
        val backgroundGranted = HealthConnectApi.canReadInBackground(context)
        val cursor = prefs.getString(HealthConnectApi.PREF_CURSOR, "").orEmpty()

        healthDisconnected = disconnected
        healthGranted = granted
        healthSummary = HealthConnectStatus.syncSummary(
            paired, available, disconnected, granted, cursor,
        )
        canSyncNow = HealthConnectStatus.canSync(paired, available, disconnected, granted)
        canConnectHealthConnect = HealthConnectStatus.canConnect(
            paired, available, disconnected, granted,
        )
        canDisconnectHealthConnect = HealthConnectStatus.canDisconnect(
            paired, available, disconnected, granted,
        )
        canRequestBackgroundAccess = HealthConnectStatus.canRequestBackground(
            paired, available, backgroundFeature, disconnected, granted, backgroundGranted,
        )
    }

    fun connectHealthConnect() {
        prefs.edit().putBoolean(HealthConnectApi.PREF_DISCONNECTED, false).apply()
        refreshHealthConnect()
    }

    fun disconnectHealthConnect() {
        prefs.edit().putBoolean(HealthConnectApi.PREF_DISCONNECTED, true).apply()
        syncFromPrefs()
        healthMessage = "Disconnected. Imported history remains in Jarvis."
    }

    fun noteBackgroundRequestOpened() {
        healthMessage = "Opening Health Connect permissions…"
    }

    fun onPermissionsResult() {
        refreshHealthConnect()
        // A manual sync runs right after permission is granted (README).
        if (canSyncNow) syncHealthConnect()
    }

    fun syncHealthConnect() {
        if (!canSyncNow) return
        val server = serverUrl
        val token = PairingApi.storedToken(prefs)
        scope.launch {
            healthMessage = "Syncing…"
            val result = withContext(Dispatchers.IO) {
                try {
                    HealthConnectApi.sync(context, server, token)
                } catch (e: Exception) {
                    HealthConnectApi.Result.retry("Health Connect sync will retry: ${e.message}")
                }
            }
            healthMessage = result.message
            refreshHealthConnect()
        }
    }
}

/** Remembers [MoreState] for the current composition and context. */
@Composable
fun rememberMoreState(): MoreState {
    val context = LocalContext.current.applicationContext
    val scope = rememberCoroutineScope()
    return remember(context) { MoreState(context, scope) }
}
