package com.jarvis.wellbeing.ui.more

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.provider.Settings
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.jarvis.wellbeing.HealthConnectApi
import com.jarvis.wellbeing.HealthConnectStatus
import com.jarvis.wellbeing.MoreSettings
import com.jarvis.wellbeing.Pairing
import com.jarvis.wellbeing.PairingApi
import com.jarvis.wellbeing.SleepEvidenceCapture
import com.jarvis.wellbeing.SleepEvidenceSettings
import com.jarvis.wellbeing.SleepEvidenceStatus
import com.jarvis.wellbeing.SleepEvidenceStore
import com.jarvis.wellbeing.WellbeingSync
import com.jarvis.wellbeing.data.coaching.CoachingApiClient
import com.jarvis.wellbeing.data.coaching.CoachingPreferences
import com.jarvis.wellbeing.finance.DefaultFinanceSmsBackfillRunner
import com.jarvis.wellbeing.finance.FinanceCaptureConfig
import com.jarvis.wellbeing.finance.FinanceCaptureStatus
import com.jarvis.wellbeing.finance.FinanceCaptureStore
import com.jarvis.wellbeing.finance.FinanceCaptureSync
import com.jarvis.wellbeing.finance.FinanceSmsBackfillRunner
import com.jarvis.wellbeing.finance.FinanceSmsBackfill
import com.jarvis.wellbeing.finance.FinanceSmsBackfillStatus
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.ZoneId

/**
 * State holder for the More tab. Keeps the pairing / Health Connect plumbing out
 * of the Composable so the screen stays a layout file; observable fields are
 * Compose state and blocking network work moves to [Dispatchers.IO].
 */
class MoreState internal constructor(
    private val context: Context,
    private val scope: CoroutineScope,
    private val backfillRunner: FinanceSmsBackfillRunner = DefaultFinanceSmsBackfillRunner,
    private val ioDispatcher: kotlinx.coroutines.CoroutineDispatcher = Dispatchers.IO,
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

    // --- Sleep evidence (#175) ---------------------------------------------

    var sleepConsent by mutableStateOf(false)
        private set
    var sleepGranted by mutableStateOf(false)
        private set
    var sleepSummary by mutableStateOf("")
        private set
    var sleepLastNight by mutableStateOf("")
        private set
    var sleepNights by mutableStateOf("")
        private set
    var canRequestSleepPermission by mutableStateOf(false)
        private set
    var canRequestUsageAccess by mutableStateOf(false)
        private set
    var sleepMessage by mutableStateOf("")
        private set

    // --- Money capture (#331) -----------------------------------------------

    var financeNotificationAccess by mutableStateOf(false)
        private set
    var financeSmsBuildEnabled by mutableStateOf(FinanceCaptureConfig.SMS_CAPTURE_ENABLED)
        private set
    var financeSmsOptIn by mutableStateOf(false)
        private set
    var financeSmsPermission by mutableStateOf(false)
        private set
    var financeAllowlist by mutableStateOf(FinanceCaptureStatus.allowlistSummary())
        private set
    var financeLastUpload by mutableStateOf("")
        private set
    var financePending by mutableStateOf("")
        private set
    var financeMessage by mutableStateOf("")
        private set
    var canEnableSmsCapture by mutableStateOf(false)
        private set
    var canUploadCapture by mutableStateOf(false)
        private set

    // --- Past bank messages one-time import (#339) ---------------------------

    var financeBackfillRunning by mutableStateOf(false)
        private set
    var financeBackfillProgress by mutableStateOf("")
        private set
    var financeBackfillSummary by mutableStateOf("")
        private set
    var financeBackfillHint by mutableStateOf<String?>(null)
        private set
    var financeBackfillLast by mutableStateOf<String?>(null)
        private set
    var canImportPastSms by mutableStateOf(false)
        private set
    var financeBackfillCanContinue by mutableStateOf(false)
        private set

    val notifications = mutableStateMapOf<MoreSettings.Notification, Boolean>()

    // --- Coaching (#191) ----------------------------------------------------

    /** The server's read-only coaching summary; null until it has been read. */
    var coachingPreferences by mutableStateOf<CoachingPreferences?>(null)
        private set
    var coachingMessage by mutableStateOf("")
        private set

    var versionName by mutableStateOf("")
        private set

    init {
        versionName = readVersionName()
        syncFromPrefs()
        refreshCoaching()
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
        refreshSleepEvidence()
        refreshFinanceCapture()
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
            if (outcome.paired) refreshCoaching()
        }
    }

    fun unpair() {
        PairingApi.unpair(context)
        // Captured notification/SMS text must not outlive the pairing.
        FinanceCaptureStore.forContext(context).clear()
        message = ""
        coachingPreferences = null
        coachingMessage = ""
        syncFromPrefs()
    }

    /**
     * Read the coaching preferences (#191). The phone never writes consent: this
     * is a summary, and "Manage on the web" opens the account settings page.
     */
    fun refreshCoaching() {
        if (!paired) {
            coachingPreferences = null
            coachingMessage = ""
            return
        }
        val token = PairingApi.storedToken(prefs)
        if (token.isEmpty()) {
            coachingPreferences = null
            coachingMessage = ""
            return
        }
        scope.launch {
            // Build from the current token: pairing can happen after this state
            // was created, and a stale blank-token client would always 401.
            val client = CoachingApiClient.fromPrefs(prefs)
            val result = withContext(Dispatchers.IO) {
                runCatching { client.loadPreferences() }
            }
            result.fold(
                onSuccess = {
                    coachingPreferences = it
                    coachingMessage = ""
                },
                onFailure = {
                    // Keep the last known summary; say nothing loudly. An unknown
                    // family is never shown as on.
                    coachingMessage = "Coaching settings aren't available right now."
                },
            )
        }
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
        sleepGranted = HealthConnectApi.hasSleepPermission(context)
    }

    // --- Sleep evidence (#175) ---------------------------------------------

    fun refreshSleepEvidence() {
        sleepConsent = prefs.getBoolean(SleepEvidenceSettings.PREF_CONSENT, false)
        sleepGranted = HealthConnectApi.hasSleepPermission(context)
        val available = HealthConnectApi.isAvailable(context)
        val usageAccess = WellbeingSync.hasUsageAccess(context)
        val snapshot = SleepEvidenceStore.forContext(context).snapshot()
        val mode = SleepEvidenceStatus.mode(
            paired = paired,
            consent = sleepConsent,
            usageAccess = usageAccess,
            healthConnectAvailable = available,
            sleepPermission = sleepGranted,
        )
        sleepSummary = SleepEvidenceStatus.summary(mode)
        sleepLastNight = SleepEvidenceStatus.lastNightLabel(
            SleepEvidenceStatus.lastNight(snapshot),
            ZoneId.systemDefault(),
        )
        sleepNights = SleepEvidenceStatus.nightsLabel(snapshot.sleepWindows.size)
        canRequestSleepPermission = SleepEvidenceStatus.canRequestSleepPermission(
            sleepConsent, available, sleepGranted,
        )
        canRequestUsageAccess = SleepEvidenceStatus.canRequestUsageAccess(
            sleepConsent, usageAccess,
        )
    }

    /**
     * Explicit opt-in/out. Turning it off deletes the retained on-device
     * evidence; turning it on captures immediately rather than waiting for the
     * next 15-minute job.
     */
    fun setSleepEvidence(enabled: Boolean) {
        val previous = prefs.getBoolean(SleepEvidenceSettings.PREF_CONSENT, false)
        prefs.edit().putBoolean(SleepEvidenceSettings.PREF_CONSENT, enabled).apply()
        if (SleepEvidenceStatus.deletesOnToggle(previous, enabled)) {
            SleepEvidenceStore.forContext(context).clear()
            prefs.edit()
                .remove(SleepEvidenceSettings.PREF_ACTIVITY_CURSOR_MS)
                .remove(SleepEvidenceSettings.PREF_ACTIVITY_STATE)
                .remove(SleepEvidenceSettings.PREF_ACTIVITY_STATE_SINCE_MS)
                .remove(SleepEvidenceSettings.PREF_SLEEP_CURSOR)
                .apply()
            sleepMessage = "Sleep evidence off. On-device evidence deleted."
        } else if (enabled) {
            sleepMessage = "Sleep evidence on."
        }
        if (enabled) {
            scope.launch {
                withContext(Dispatchers.IO) {
                    SleepEvidenceCapture.captureIfEnabled(context)
                }
                refreshSleepEvidence()
            }
        } else {
            refreshSleepEvidence()
        }
    }

    fun noteUsageAccessRequestOpened() {
        sleepMessage = "Opening Usage Access settings…"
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
        refreshSleepEvidence()
        // A manual sync runs right after permission is granted (README).
        if (canSyncNow) {
            syncHealthConnect()
        } else if (sleepConsent) {
            // Sleep may now be readable even when the core sync is not ready.
            scope.launch {
                withContext(Dispatchers.IO) {
                    SleepEvidenceCapture.captureIfEnabled(context)
                }
                refreshSleepEvidence()
            }
        }
    }

    // --- Money capture (#331) -----------------------------------------------

    /** Re-read notification access, SMS opt-in and the last upload, quietly. */
    fun refreshFinanceCapture() {
        val store = FinanceCaptureStore.forContext(context)
        financeNotificationAccess = NotificationManagerCompat
            .getEnabledListenerPackages(context)
            .contains(context.packageName)
        financeSmsBuildEnabled = FinanceCaptureConfig.SMS_CAPTURE_ENABLED
        financeSmsOptIn = store.smsOptIn()
        financeSmsPermission = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_SMS,
        ) == PackageManager.PERMISSION_GRANTED
        financeLastUpload = FinanceCaptureStatus.lastUploadLabel(
            lastUploadAtMs = store.lastUploadAtMs(),
            uploaded = store.lastUploadCount(),
            error = store.lastError(),
            nowMs = System.currentTimeMillis(),
        )
        financePending = FinanceCaptureStatus.pendingLabel(store.pendingCount())
        canEnableSmsCapture = FinanceCaptureConfig.SMS_CAPTURE_ENABLED &&
            !(financeSmsOptIn && financeSmsPermission)
        canUploadCapture = FinanceCaptureStatus.canUpload(paired, store.pendingCount())

        financeBackfillHint = FinanceSmsBackfillStatus.disabledHint(
            buildEnabled = financeSmsBuildEnabled,
            paired = paired,
            optedIn = financeSmsOptIn,
            permissionGranted = financeSmsPermission,
        )
        canImportPastSms = FinanceSmsBackfillStatus.canImport(
            buildEnabled = financeSmsBuildEnabled,
            paired = paired,
            optedIn = financeSmsOptIn,
            permissionGranted = financeSmsPermission,
            running = financeBackfillRunning,
        )
        financeBackfillLast = FinanceSmsBackfillStatus.lastImportLabel(
            lastImportAtMs = store.lastBackfillAtMs(),
            nowMs = System.currentTimeMillis(),
        )
        val cutoff = store.backfillCutoffMs()
        val windowStart = System.currentTimeMillis() - FinanceSmsBackfill.WINDOW_MS
        financeBackfillCanContinue = cutoff != null && cutoff > windowStart
    }

    /** Deep-links to the system notification-access screen; the OS owns the grant. */
    fun openNotificationAccessSettings() {
        financeMessage = "Opening notification access…"
        runCatching {
            context.startActivity(
                Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
        }
    }

    /** SMS opt-in: requires the runtime READ_SMS grant before capture starts. */
    fun setSmsOptIn(enabled: Boolean) {
        FinanceCaptureStore.forContext(context).setSmsOptIn(enabled)
        financeMessage = if (enabled) {
            "Bank SMS capture on. Only allowlisted bank senders are read."
        } else {
            "Bank SMS capture off. Queued SMS captures deleted."
        }
        refreshFinanceCapture()
    }

    fun onSmsPermissionResult(granted: Boolean) {
        if (granted) {
            FinanceCaptureStore.forContext(context).setSmsOptIn(true)
            financeMessage = "Bank SMS capture on."
        } else {
            financeMessage = "SMS access not granted; SMS capture stays off."
        }
        refreshFinanceCapture()
    }

    /** Manual retry for queued captures (quiet when nothing is waiting). */
    fun uploadCaptureNow() {
        if (!paired) {
            financeMessage = FinanceCaptureStatus.STATUS_NOT_PAIRED
            return
        }
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching { FinanceCaptureSync.uploadPending(context) }.getOrNull()
            }
            financeMessage = when {
                result == null -> FinanceCaptureStatus.STATUS_NOT_PAIRED
                result.error != null -> result.error
                result.uploaded == 0 -> "Nothing waiting to upload."
                else -> "Uploaded ${result.uploaded} capture(s) for review."
            }
            refreshFinanceCapture()
        }
    }

    /**
     * One-time past-SMS import (#339): scan on-device; import marks provenance and
     * the server books clear spends / stages uncertain ones like live capture.
     *
     * Blocking inbox reads + uploads run on IO; Compose state is updated from the
     * main scope. Preconditions are the same SMS opt-in/permission/paired gates
     * as live capture, so a run can never bypass consent.
     */
    fun importPastSms() {
        if (financeBackfillRunning) return
        val hint = financeBackfillHint
        if (hint != null) {
            financeMessage = hint
            return
        }
        financeBackfillRunning = true
        financeBackfillProgress = "Reading messages…"
        financeBackfillSummary = ""
        scope.launch {
            val result = withContext(ioDispatcher) {
                runCatching {
                    backfillRunner.run(context) { progress ->
                        val label = FinanceSmsBackfillStatus.progressLabel(progress)
                        scope.launch { financeBackfillProgress = label }
                    }
                }
            }
            financeBackfillRunning = false
            result.fold(
                onSuccess = { summary ->
                    financeBackfillSummary = FinanceSmsBackfillStatus.summaryLabel(summary)
                    if (summary.imported > 0 && !summary.cancelled && summary.error == null) {
                        FinanceCaptureStore.forContext(context)
                            .markBackfill(System.currentTimeMillis())
                    }
                },
                onFailure = {
                    financeBackfillSummary = "Import failed. Retry to continue where it stopped."
                },
            )
            refreshFinanceCapture()
        }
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
            refreshSleepEvidence()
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
