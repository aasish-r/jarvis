package com.jarvis.wellbeing.ui.more

import android.Manifest
import android.content.Intent
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.jarvis.wellbeing.HealthConnectApi
import com.jarvis.wellbeing.HealthConnectStatus
import com.jarvis.wellbeing.finance.FinanceCaptureStatus
import com.jarvis.wellbeing.finance.FinanceSmsBackfillStatus
import com.jarvis.wellbeing.MoreSettings
import com.jarvis.wellbeing.Pairing
import com.jarvis.wellbeing.SleepEvidenceStatus
import com.jarvis.wellbeing.data.coaching.CoachingPreferences
import com.jarvis.wellbeing.data.coaching.familyLabel
import com.jarvis.wellbeing.data.coaching.pushLevelLabel
import com.jarvis.wellbeing.ui.components.JarvisHeader
import com.jarvis.wellbeing.ui.openInBrowser
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.TextOncardDark

/**
 * The More tab (mockup screen A3). It absorbs the device machinery the retired
 * single-activity UI carried: pairing, Health Connect, notification toggles and
 * the About block. Data lives in [MoreState]; this file is layout only.
 */
@Composable
fun MoreScreen(
    modifier: Modifier = Modifier,
    state: MoreState = rememberMoreState(),
    badge: String? = null,
    onOpenBell: () -> Unit = {},
) {
    val context = LocalContext.current
    val permissionIntentLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult(),
    ) { state.onPermissionsResult() }
    val permissionRequestLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestMultiplePermissions(),
    ) { state.onPermissionsResult() }
    val smsPermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission(),
    ) { granted -> state.onSmsPermissionResult(granted) }
    val requestPermissions: () -> Unit = {
        // Android 14+ exposes Health Connect permissions to the platform
        // runtime-permission API; older devices use the Health Connect contract.
        if (android.os.Build.VERSION.SDK_INT >= 34) {
            permissionRequestLauncher.launch(HealthConnectApi.permissions(context).toTypedArray())
        } else {
            permissionIntentLauncher.launch(HealthConnectApi.permissionIntent(context))
        }
    }
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                state.refreshHealthConnect()
                state.refreshFinanceCapture()
                state.refreshCoaching()
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    val tokens = LocalJarvisTokens.current
    Column(
        modifier = modifier
            .fillMaxSize()
            .background(tokens.bgPage)
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 22.dp)
            .testTag("screen_more"),
    ) {
        JarvisHeader(
            badge = badge,
            onBellClick = onOpenBell,
            contentPadding = PaddingValues(top = 10.dp, bottom = 12.dp),
        ) {
            Column {
                Text(
                    text = "JARVIS FOR ANDROID",
                    style = MaterialTheme.typography.labelSmall,
                    color = tokens.textMuted,
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "More",
                    style = MaterialTheme.typography.headlineMedium,
                    color = tokens.textPrimary,
                )
            }
        }

        SectionLabel("Connection")
        ConnectionCard(state)

        SectionLabel("Health Connect")
        HealthConnectCard(
            state = state,
            onRequestPermissions = requestPermissions,
        )

        SectionLabel("Sleep evidence")
        SleepEvidenceCard(
            state = state,
            onRequestPermissions = requestPermissions,
            onOpenUsageAccess = {
                state.noteUsageAccessRequestOpened()
                runCatching {
                    context.startActivity(Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS))
                }
            },
        )

        SectionLabel("Money capture")
        MoneyCaptureCard(
            state = state,
            onOpenNotificationAccess = state::openNotificationAccessSettings,
            onToggleSms = { enabled ->
                if (!enabled) {
                    state.setSmsOptIn(false)
                } else if (state.financeSmsPermission) {
                    state.setSmsOptIn(true)
                } else {
                    smsPermissionLauncher.launch(Manifest.permission.READ_SMS)
                }
            },
            onRequestSmsPermission = { smsPermissionLauncher.launch(Manifest.permission.READ_SMS) },
        )

        SectionLabel("Notifications")
        NotificationsCard(state)

        SectionLabel("Coaching")
        CoachingCard(
            state = state,
            onManageOnWeb = {
                openInBrowser(context, state.serverUrl)
            },
        )

        SectionLabel("About")
        AboutCard(state.versionName)

        Spacer(Modifier.height(28.dp))
    }
}

// --- Connection -------------------------------------------------------------

@Composable
private fun ConnectionCard(state: MoreState) {
    val tokens = LocalJarvisTokens.current
    MoreCard(testTag = "card_connection") {
        if (state.paired) {
            SetRow("Server", state.serverUrl, last = false)
            SetRow("Device", state.deviceLabel, last = false)
            StatusRow("Status", Pairing.statusSummary(true), ok = true)
            CardFoot {
                Text(
                    text = "Unpair",
                    style = MaterialTheme.typography.labelLarge,
                    color = tokens.red,
                    modifier = Modifier
                        .clip(JarvisPill)
                        .clickable(role = Role.Button, onClick = state::unpair)
                        .padding(horizontal = 4.dp, vertical = 4.dp)
                        .testTag("action_unpair"),
                )
            }
        } else {
            SetRow("Server", state.serverUrl, last = false)
            StatusRow("Status", Pairing.statusSummary(false), ok = false)
            Spacer(Modifier.height(4.dp))
            PairingFields(state)
        }
    }
}

@Composable
private fun PairingFields(state: MoreState) {
    var code by remember { mutableStateOf(state.pairCode) }
    val tokens = LocalJarvisTokens.current
    Column {
        if (state.serverUrlField) {
            OutlinedTextField(
                value = state.serverUrlInput,
                onValueChange = state::onServerUrlChange,
                singleLine = true,
                label = { Text("Server URL") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                colors = jarvisFieldColors(),
                modifier = Modifier
                    .fillMaxWidth()
                    .testTag("field_server_url"),
            )
            Spacer(Modifier.height(10.dp))
        } else {
            Text(
                text = state.serverUrl,
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.textMuted,
                modifier = Modifier.clickable { state.showServerUrlField() },
            )
            Spacer(Modifier.height(10.dp))
        }
        OutlinedTextField(
            value = code,
            onValueChange = {
                code = it
                state.onPairCodeChange(it)
            },
            singleLine = true,
            label = { Text("Pairing code") },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii),
            colors = jarvisFieldColors(),
            modifier = Modifier
                .fillMaxWidth()
                .testTag("field_pair_code"),
        )
        Spacer(Modifier.height(12.dp))
        PrimaryButton(
            label = "Pair",
            enabled = !state.busy,
            onClick = { state.pair(code) },
            testTag = "action_pair",
        )
        state.message.takeIf { it.isNotEmpty() }?.let { message ->
            Spacer(Modifier.height(8.dp))
            Text(
                text = message,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textMuted,
                modifier = Modifier.testTag("pairing_message"),
            )
        }
    }
}

// --- Health Connect ---------------------------------------------------------

@Composable
private fun HealthConnectCard(
    state: MoreState,
    onRequestPermissions: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    MoreCard(testTag = "card_health_connect") {
        StatusRow(
            label = "Sync",
            value = state.healthSummary,
            ok = state.healthSummary == "Synced",
        )
        HealthConnectStatus.dataTypes().forEachIndexed { index, dataType ->
            val last = index == HealthConnectStatus.dataTypes().lastIndex
            SetRow(
                dataType,
                HealthConnectStatus.dataTypeStatus(
                    dataType,
                    state.healthGranted,
                    state.sleepGranted,
                ),
                last = last,
            )
        }
        CardFoot {
            GhostButton(
                label = "Sync now",
                enabled = state.canSyncNow,
                onClick = state::syncHealthConnect,
                testTag = "action_health_sync",
            )
        }
        if (state.canConnectHealthConnect) {
            Spacer(Modifier.height(8.dp))
            GhostButton(
                label = if (state.healthDisconnected) "Reconnect" else "Connect",
                enabled = true,
                onClick = {
                    state.connectHealthConnect()
                    onRequestPermissions()
                },
                testTag = "action_health_connect",
            )
        }
        if (state.canRequestBackgroundAccess) {
            Spacer(Modifier.height(8.dp))
            GhostButton(
                label = "Allow background access",
                enabled = true,
                onClick = {
                    state.noteBackgroundRequestOpened()
                    onRequestPermissions()
                },
                testTag = "action_health_background",
            )
        }
        if (state.canDisconnectHealthConnect) {
            Spacer(Modifier.height(8.dp))
            Text(
                text = "Disconnect",
                style = MaterialTheme.typography.labelLarge,
                color = tokens.textMuted,
                modifier = Modifier
                    .clip(JarvisPill)
                    .clickable(role = Role.Button, onClick = state::disconnectHealthConnect)
                    .padding(horizontal = 4.dp, vertical = 4.dp)
                    .testTag("action_health_disconnect"),
            )
        }
        state.healthMessage.takeIf { it.isNotEmpty() }?.let { message ->
            Spacer(Modifier.height(8.dp))
            Text(
                text = message,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textMuted,
                modifier = Modifier.testTag("health_message"),
            )
        }
    }
}

// --- Sleep evidence (#175) --------------------------------------------------

@Composable
private fun SleepEvidenceCard(
    state: MoreState,
    onRequestPermissions: () -> Unit,
    onOpenUsageAccess: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    MoreCard(testTag = "card_sleep_evidence") {
        ToggleRow(
            label = "Sleep evidence from this phone",
            checked = state.sleepConsent,
            onCheckedChange = state::setSleepEvidence,
            last = false,
            testTag = "toggle_sleep_evidence",
        )
        SetRow("Status", state.sleepSummary, last = false)
        SetRow("Last night", state.sleepLastNight, last = false)
        SetRow("Retained", state.sleepNights, last = true)
        Spacer(Modifier.height(8.dp))
        Text(
            text = SleepEvidenceStatus.consentCopy(),
            style = MaterialTheme.typography.bodySmall,
            color = tokens.textDim,
        )
        if (state.canRequestSleepPermission) {
            Spacer(Modifier.height(8.dp))
            GhostButton(
                label = "Allow sleep data",
                enabled = true,
                onClick = onRequestPermissions,
                testTag = "action_sleep_permission",
            )
        }
        if (state.canRequestUsageAccess) {
            Spacer(Modifier.height(8.dp))
            GhostButton(
                label = "Allow usage access",
                enabled = true,
                onClick = onOpenUsageAccess,
                testTag = "action_sleep_usage",
            )
        }
        state.sleepMessage.takeIf { it.isNotEmpty() }?.let { message ->
            Spacer(Modifier.height(8.dp))
            Text(
                text = message,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textMuted,
                modifier = Modifier.testTag("sleep_message"),
            )
        }
    }
}

// --- Money capture (#331) ----------------------------------------------------

@Composable
private fun MoneyCaptureCard(
    state: MoreState,
    onOpenNotificationAccess: () -> Unit,
    onToggleSms: (Boolean) -> Unit,
    onRequestSmsPermission: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    var showBackfillConfirm by remember { mutableStateOf(false) }
    if (showBackfillConfirm) {
        AlertDialog(
            onDismissRequest = { showBackfillConfirm = false },
            containerColor = tokens.bgCard,
            title = {
                Text(
                    text = if (state.financeBackfillCanContinue) {
                        "Continue importing older bank SMS?"
                    } else {
                        "Import past bank SMS?"
                    },
                    style = MaterialTheme.typography.headlineSmall,
                    color = tokens.textPrimary,
                )
            },
            text = {
                Text(
                    text = FinanceSmsBackfillStatus.CONFIRMATION,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textMuted,
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showBackfillConfirm = false
                        state.importPastSms()
                    },
                    shape = MaterialTheme.shapes.medium,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = tokens.textPrimary,
                        contentColor = tokens.bgPage,
                    ),
                ) {
                    Text("Import", style = MaterialTheme.typography.bodySmall)
                }
            },
            dismissButton = {
                OutlinedButton(
                    onClick = { showBackfillConfirm = false },
                    shape = MaterialTheme.shapes.medium,
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = tokens.textMuted),
                ) {
                    Text("Cancel", style = MaterialTheme.typography.bodySmall)
                }
            },
        )
    }
    MoreCard(testTag = "card_money_capture") {
        StatusRow(
            label = "Notification access",
            value = FinanceCaptureStatus.notificationAccessLabel(state.financeNotificationAccess),
            ok = state.financeNotificationAccess,
        )
        SetRow("Reads alerts from", state.financeAllowlist, last = false)
        if (state.financeSmsBuildEnabled) {
            ToggleRow(
                label = "Bank SMS (personal build only)",
                checked = state.financeSmsOptIn,
                onCheckedChange = onToggleSms,
                last = false,
                testTag = "toggle_finance_sms",
            )
            SetRow(
                "SMS access",
                FinanceCaptureStatus.smsOptInLabel(
                    buildEnabled = true,
                    optedIn = state.financeSmsOptIn,
                    permissionGranted = state.financeSmsPermission,
                ),
                last = false,
            )
        }
        SetRow("Last upload", state.financeLastUpload, last = false)
        SetRow("Waiting", state.financePending, last = true)
        Spacer(Modifier.height(8.dp))
        Text(
            text = FinanceCaptureStatus.summaryCopy(),
            style = MaterialTheme.typography.bodySmall,
            color = tokens.textDim,
        )
        if (!state.financeNotificationAccess) {
            Spacer(Modifier.height(8.dp))
            GhostButton(
                label = "Allow notification access",
                enabled = true,
                onClick = onOpenNotificationAccess,
                testTag = "action_notification_access",
            )
        }
        if (state.financeSmsBuildEnabled && state.financeSmsOptIn && !state.financeSmsPermission) {
            Spacer(Modifier.height(8.dp))
            GhostButton(
                label = "Allow SMS access",
                enabled = true,
                onClick = onRequestSmsPermission,
                testTag = "action_sms_permission",
            )
        }
        if (state.canUploadCapture) {
            Spacer(Modifier.height(8.dp))
            GhostButton(
                label = "Upload now",
                enabled = true,
                onClick = state::uploadCaptureNow,
                testTag = "action_finance_upload",
            )
        }
        if (state.financeSmsBuildEnabled) {
            Spacer(Modifier.height(12.dp))
            HorizontalDivider(thickness = 1.dp, color = tokens.borderSubtle)
            Spacer(Modifier.height(12.dp))
            Text(
                text = "Past bank messages",
                style = MaterialTheme.typography.labelLarge,
                color = tokens.textPrimary,
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = FinanceSmsBackfillStatus.EXPLAINER,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textDim,
                modifier = Modifier.testTag("finance_backfill_explainer"),
            )
            state.financeBackfillHint?.let { hint ->
                Spacer(Modifier.height(6.dp))
                Text(
                    text = hint,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textMuted,
                    modifier = Modifier.testTag("finance_backfill_hint"),
                )
            }
            if (state.financeBackfillLast != null) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = state.financeBackfillLast.orEmpty(),
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textDim,
                    modifier = Modifier.testTag("finance_backfill_last"),
                )
            }
            if (state.financeBackfillCanContinue) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = FinanceSmsBackfillStatus.CONTINUE_HINT,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textDim,
                    modifier = Modifier.testTag("finance_backfill_continue_hint"),
                )
            }
            Spacer(Modifier.height(8.dp))
            GhostButton(
                label = if (state.financeBackfillCanContinue) {
                    "Continue past bank SMS"
                } else {
                    "Import past bank SMS"
                },
                enabled = state.canImportPastSms,
                onClick = { showBackfillConfirm = true },
                testTag = "action_finance_backfill",
            )
            if (state.financeBackfillRunning) {
                Spacer(Modifier.height(8.dp))
                Text(
                    text = state.financeBackfillProgress,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textMuted,
                    modifier = Modifier.testTag("finance_backfill_progress"),
                )
            }
            state.financeBackfillSummary.takeIf { it.isNotEmpty() }?.let { summary ->
                Spacer(Modifier.height(8.dp))
                Text(
                    text = summary,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textSecondary,
                    modifier = Modifier.testTag("finance_backfill_summary"),
                )
            }
            Spacer(Modifier.height(6.dp))
            Text(
                text = FinanceSmsBackfillStatus.NOT_RECOVERABLE,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textDim,
                modifier = Modifier.testTag("finance_backfill_note"),
            )
        }
        state.financeMessage.takeIf { it.isNotEmpty() }?.let { message ->
            Spacer(Modifier.height(8.dp))
            Text(
                text = message,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textMuted,
                modifier = Modifier.testTag("money_capture_message"),
            )
        }
        Spacer(Modifier.height(8.dp))
        Text(
            text = "Capture is best-effort: notifications posted before access was granted are " +
                "not seen, and a force-stopped app or aggressive battery saver can stop it until " +
                "Jarvis is opened again.",
            style = MaterialTheme.typography.bodySmall,
            color = tokens.textDim,
            modifier = Modifier.testTag("money_capture_note"),
        )
    }
}

// --- Notifications ----------------------------------------------------------

@Composable
private fun NotificationsCard(state: MoreState) {
    MoreCard(testTag = "card_notifications") {
        val entries = MoreSettings.Notification.entries
        entries.forEachIndexed { index, setting ->
            ToggleRow(
                label = setting.label,
                checked = state.notifications[setting] ?: setting.default,
                onCheckedChange = { state.setNotification(setting, it) },
                last = index == entries.lastIndex,
                testTag = "toggle_${setting.prefKey}",
            )
        }
    }
}

// --- Coaching (#191) -------------------------------------------------------

/**
 * The read-only coaching summary: what the coach may read, the push level, and
 * the method set. Consent is account-level and edited on the web only, so every
 * row here is a statement, never a control.
 */
@Composable
private fun CoachingCard(state: MoreState, onManageOnWeb: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    val preferences = state.coachingPreferences
    MoreCard(testTag = "card_coaching") {
        if (!state.paired) {
            Text(
                text = "Pair this device to see what the coach may read.",
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.textMuted,
            )
        } else if (preferences == null) {
            Text(
                text = state.coachingMessage.ifEmpty {
                    "Coaching settings aren't available right now."
                },
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.textMuted,
            )
        } else {
            CoachingPreferencesRows(preferences)
            if (state.coachingMessage.isNotEmpty()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = state.coachingMessage,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textMuted,
                )
            }
            Spacer(Modifier.height(10.dp))
            GhostButton(
                label = "Manage on the web",
                enabled = true,
                onClick = onManageOnWeb,
                testTag = "action_coaching_web",
            )
            Text(
                text = "Editing consent and methods happens in Jarvis settings.",
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textDim,
                modifier = Modifier.padding(top = 6.dp),
            )
        }
    }
}

@Composable
private fun CoachingPreferencesRows(preferences: CoachingPreferences) {
    preferences.families.forEach { family ->
        SetRow(
            label = familyLabel(family.key),
            value = if (family.enabled) "On" else "Off",
            last = false,
        )
    }
    SetRow(label = "Push level", value = pushLevelLabel(preferences.pushLevel), last = preferences.methods.isEmpty())
    preferences.methods.forEachIndexed { index, method ->
        SetRow(
            label = method.name,
            value = if (method.enabled) "On" else "Off",
            last = index == preferences.methods.lastIndex,
        )
    }
}

// --- About ------------------------------------------------------------------

@Composable
private fun AboutCard(versionName: String) {
    MoreCard(testTag = "card_about") {
        SetRow("Version", versionName, last = true)
    }
}

// --- Building blocks --------------------------------------------------------

@Composable
private fun SectionLabel(text: String) {
    val tokens = LocalJarvisTokens.current
    Text(
        text = text.uppercase(),
        style = MaterialTheme.typography.labelSmall,
        color = tokens.textDim,
        modifier = Modifier.padding(start = 2.dp, top = 14.dp, bottom = 8.dp),
    )
}

@Composable
private fun MoreCard(testTag: String, content: @Composable () -> Unit) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(tokens.bgCard, RoundedCornerShape(8.dp))
            .border(1.dp, tokens.borderDefault, RoundedCornerShape(8.dp))
            .padding(horizontal = 14.dp, vertical = 12.dp)
            .testTag(testTag),
    ) {
        content()
    }
}

@Composable
private fun SetRow(label: String, value: String, last: Boolean) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            color = tokens.textPrimary,
            modifier = Modifier.weight(1f),
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodySmall,
            color = tokens.textDim,
        )
    }
    if (!last) {
        HorizontalDivider(thickness = 1.dp, color = tokens.borderSubtle)
    }
}

@Composable
private fun StatusRow(label: String, value: String, ok: Boolean) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            color = tokens.textPrimary,
            modifier = Modifier.weight(1f),
        )
        if (ok) {
            Box(
                modifier = Modifier
                    .size(6.dp)
                    .clip(CircleShape)
                    .background(tokens.gold),
            )
            Spacer(Modifier.width(6.dp))
        }
        Text(
            text = value,
            style = MaterialTheme.typography.bodySmall,
            color = if (ok) tokens.textMuted else tokens.textDim,
        )
    }
    HorizontalDivider(thickness = 1.dp, color = tokens.borderSubtle)
}

@Composable
private fun ToggleRow(
    label: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    last: Boolean,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            color = tokens.textPrimary,
            modifier = Modifier.weight(1f),
        )
        JarvisToggle(
            checked = checked,
            onCheckedChange = onCheckedChange,
            testTag = testTag,
        )
    }
    if (!last) {
        HorizontalDivider(thickness = 1.dp, color = tokens.borderSubtle)
    }
}

/**
 * The mockup `.toggle`: a 40x23 pill that turns gold, never green. Built by hand
 * rather than Material's `Switch` so the off/on colours stay on-system.
 */
@Composable
private fun JarvisToggle(
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .width(40.dp)
            .height(23.dp)
            .clip(JarvisPill)
            .background(if (checked) tokens.gold else tokens.bgChip)
            .border(
                1.dp,
                if (checked) tokens.gold else tokens.borderDefault,
                JarvisPill,
            )
            .clickable(role = Role.Switch) { onCheckedChange(!checked) }
            .testTag(testTag),
        contentAlignment = if (checked) Alignment.CenterEnd else Alignment.CenterStart,
    ) {
        Box(
            modifier = Modifier
                .padding(horizontal = 3.dp)
                .size(16.dp)
                .clip(CircleShape)
                .background(tokens.bgCard)
                .border(1.dp, if (checked) tokens.gold else tokens.borderDefault, CircleShape),
        )
    }
}

@Composable
private fun CardFoot(content: @Composable () -> Unit) {
    val tokens = LocalJarvisTokens.current
    Column(modifier = Modifier.fillMaxWidth()) {
        HorizontalDivider(thickness = 1.dp, color = tokens.borderSubtle)
        Spacer(Modifier.height(10.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.End,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            content()
        }
    }
}

@Composable
private fun PrimaryButton(
    label: String,
    enabled: Boolean,
    onClick: () -> Unit,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(6.dp))
            .background(if (enabled) BgButtonPrimary else tokens.bgChip)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(vertical = 12.dp)
            .testTag(testTag),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) TextOncardDark else tokens.textDisabled,
        )
    }
}

@Composable
private fun GhostButton(
    label: String,
    enabled: Boolean,
    onClick: () -> Unit,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .border(1.dp, tokens.borderDefault, RoundedCornerShape(6.dp))
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 8.dp)
            .testTag(testTag),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) tokens.textSecondary else tokens.textDisabled,
        )
    }
}

@Composable
private fun jarvisFieldColors() = TextFieldDefaults.colors(
    focusedContainerColor = LocalJarvisTokens.current.bgEdit,
    unfocusedContainerColor = LocalJarvisTokens.current.bgEdit,
    focusedIndicatorColor = LocalJarvisTokens.current.borderFocus,
    unfocusedIndicatorColor = LocalJarvisTokens.current.borderDefault,
    focusedTextColor = LocalJarvisTokens.current.textPrimary,
    unfocusedTextColor = LocalJarvisTokens.current.textPrimary,
    focusedLabelColor = LocalJarvisTokens.current.textMuted,
    unfocusedLabelColor = LocalJarvisTokens.current.textMuted,
)
