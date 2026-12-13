package com.jarvis.wellbeing.ui.more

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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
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
import com.jarvis.wellbeing.FocusPauseScheduler
import com.jarvis.wellbeing.HealthConnectApi
import com.jarvis.wellbeing.HealthConnectStatus
import com.jarvis.wellbeing.MoreSettings
import com.jarvis.wellbeing.Pairing
import com.jarvis.wellbeing.SleepEvidenceStatus
import com.jarvis.wellbeing.ui.openInBrowser
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.Scrim
import com.jarvis.wellbeing.ui.theme.TextOncardDark

/**
 * The device settings sheet behind the header avatar (#577 AC8, mock
 * `final-PhoneDevice.dc.html`). It holds what only the phone does: pairing,
 * Health Connect and wellbeing sync, sleep evidence, notifications (focus
 * check-in reminders included), pause during focus, then Open Settings on web
 * and Log out. Account settings live on the web. Data lives in [MoreState];
 * this file is layout only.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DeviceSettingsSheet(
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
    state: MoreState = rememberMoreState(),
) {
    val tokens = LocalJarvisTokens.current
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = tokens.bgEdit,
        scrimColor = Scrim,
        modifier = modifier,
    ) {
        DeviceSettingsContent(state = state, onClose = onDismiss)
    }
}

/** The sheet's body, separate so it renders in a test without the sheet. */
@Composable
fun DeviceSettingsContent(
    state: MoreState,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val permissionIntentLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult(),
    ) { state.onPermissionsResult() }
    val permissionRequestLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestMultiplePermissions(),
    ) { state.onPermissionsResult() }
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
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    val tokens = LocalJarvisTokens.current
    Column(
        modifier = modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp)
            .testTag("sheet_device_settings"),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = 64.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "This phone",
                    style = MaterialTheme.typography.headlineSmall,
                    color = tokens.textPrimary,
                )
                Text(
                    text = if (state.paired) state.deviceLabel else Pairing.statusSummary(false),
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textSecondary,
                )
            }
            Box(
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .clickable(role = Role.Button, onClick = onClose)
                    .testTag("action_close_settings"),
                contentAlignment = Alignment.Center,
            ) {
                Text(text = "\u2715", style = MaterialTheme.typography.bodyLarge, color = tokens.textSecondary)
            }
        }

        SectionLabel("Pairing")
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

        SectionLabel("Notifications")
        NotificationsCard(state)

        SectionLabel("Focus")
        FocusPauseRow(
            onOpen = { runCatching { context.startActivity(FocusPauseScheduler.setupIntent(context)) } },
        )

        Spacer(Modifier.height(8.dp))
        HorizontalDivider(thickness = 1.dp, color = tokens.borderDefault)
        SheetLink(
            label = "Open Settings on web",
            color = tokens.umber,
            testTag = "action_open_web_settings",
            onClick = { openInBrowser(context, state.serverUrl.trimEnd('/') + "/settings") },
        )
        if (state.paired) {
            SheetLink(
                label = "Log out",
                color = tokens.textPrimary,
                testTag = "action_log_out",
                onClick = state::unpair,
            )
        }
        Text(
            text = "Version ${state.versionName}",
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textMuted,
            modifier = Modifier.padding(top = 8.dp, bottom = 24.dp),
        )
    }
}

@Composable
private fun SheetLink(label: String, color: androidx.compose.ui.graphics.Color, testTag: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 56.dp)
            .clickable(role = Role.Button, onClick = onClick)
            .testTag(testTag),
        contentAlignment = Alignment.CenterStart,
    ) {
        Text(text = label, style = MaterialTheme.typography.labelLarge, color = color)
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

// --- Pause during focus (#557) ---------------------------------------------

/** Opens the pause's rationale screen, which asks for the two permissions it needs. */
@Composable
private fun FocusPauseRow(onOpen: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    MoreCard(testTag = "card_focus_pause") {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clickable(role = Role.Button, onClick = onOpen)
                .padding(vertical = 10.dp)
                .testTag("action_focus_pause"),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "Pause during focus",
                style = MaterialTheme.typography.bodyLarge,
                color = tokens.textPrimary,
                modifier = Modifier.weight(1f),
            )
            Text(
                text = "Set up",
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textDim,
            )
        }
    }
}

// --- Building blocks --------------------------------------------------------

@Composable
private fun SectionLabel(text: String) {
    val tokens = LocalJarvisTokens.current
    Text(
        text = text,
        style = MaterialTheme.typography.labelMedium,
        color = tokens.textMuted,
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
