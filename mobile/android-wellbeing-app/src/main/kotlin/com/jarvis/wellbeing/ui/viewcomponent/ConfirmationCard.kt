package com.jarvis.wellbeing.ui.viewcomponent

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.conversation.ConfirmationItem
import com.jarvis.wellbeing.data.conversation.ConfirmationPayload
import com.jarvis.wellbeing.data.conversation.ConfirmationState
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/**
 * The capitalised, question-formed title for a confirmation. The server's
 * `summary` is a lowercase sentence ("delete 3 completed tasks"); the card
 * presents it as the decision at hand (mockup B4: "Delete 3 completed
 * tasks?").
 */
internal fun confirmationTitle(summary: String?): String {
    val base = summary?.trim()?.takeIf { it.isNotEmpty() } ?: "The Assistant needs your confirmation"
    val capitalized = base.replaceFirstChar { it.uppercase() }
    return if (capitalized.endsWith("?") || capitalized.endsWith(".")) capitalized else "$capitalized?"
}

/**
 * The verb on the red action button. A delete-capability reads "Delete"; every
 * other staged action reads "Approve" (mirrors the web's confirmation card).
 */
internal fun confirmationVerb(capability: String?): String =
    if (capability?.contains("delete") == true) "Delete" else "Approve"

/**
 * The inline confirmation View Component (mockup B4): a high-priority card
 * with the 3 px red left border and red "Confirm" eyebrow, the decision
 * spelled out, and Cancel (the safe ghost default) beside the sole red action.
 * Renders inline in the thread, never as a modal (ADR-0030).
 */
@Composable
internal fun ConfirmationCard(
    payload: ConfirmationPayload,
    state: ConfirmationState,
    onApprove: () -> Unit,
    onCancel: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    ViewComponentCard(
        accent = tokens.red,
        modifier = modifier.testTag("view_confirmation"),
    ) {
        ViewComponentEyebrow("Confirm", color = tokens.red)
        Text(
            text = confirmationTitle(payload.summary),
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textPrimary,
            modifier = Modifier.testTag("view_confirmation_title"),
        )
        if (payload.items.isNotEmpty()) {
            ConfirmationItemList(
                items = payload.items,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 2.dp),
            )
        }
        // A card the server reports as resolved (a reloaded thread) shows how it
        // ended, whatever this device's local tap state says.
        val resolvedLabel = confirmationResolvedLabel(payload)
        when {
            resolvedLabel != null -> Text(
                text = resolvedLabel,
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
                modifier = Modifier.testTag("view_confirmation_handled"),
            )
            else -> ConfirmationActions(payload, state, onApprove, onCancel)
        }
    }
}

/** "Deleted" / "Cancelled" / "Expired" for a resolved card, null while it is open. */
internal fun confirmationResolvedLabel(payload: ConfirmationPayload): String? = when (payload.status) {
    "approved" -> if (payload.capability?.contains("delete") == true) "Deleted" else "Done"
    "rejected" -> "Cancelled"
    "expired" -> "Expired"
    else -> null
}

@Composable
private fun ConfirmationActions(
    payload: ConfirmationPayload,
    state: ConfirmationState,
    onApprove: () -> Unit,
    onCancel: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    run {
        when (state) {
            ConfirmationState.Handled -> Text(
                text = "Handled.",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
                modifier = Modifier.testTag("view_confirmation_handled"),
            )
            ConfirmationState.Resolving -> Text(
                text = "Working…",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
            )
            ConfirmationState.Failed -> Text(
                text = "That action couldn't be applied.",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.red,
            )
            ConfirmationState.Idle -> Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                ConfirmationButton(
                    label = "Cancel",
                    danger = false,
                    onClick = onCancel,
                    testTag = "view_confirmation_cancel",
                )
                ConfirmationButton(
                    label = confirmationVerb(payload.capability),
                    danger = true,
                    onClick = onApprove,
                    testTag = "view_confirmation_approve",
                )
            }
        }
    }
}

/**
 * The affected records under the summary (mockup B4): each row a gold check
 * beside its label, quiet enough to sit under the red decision but explicit
 * about exactly what the staged action will touch.
 */
@Composable
private fun ConfirmationItemList(
    items: List<ConfirmationItem>,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Column(modifier = modifier.testTag("view_confirmation_items")) {
        items.forEach { item ->
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(
                    imageVector = Icons.Filled.Check,
                    contentDescription = null,
                    tint = tokens.gold,
                    modifier = Modifier.size(13.dp),
                )
                Text(
                    text = item.label,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textSecondary,
                )
            }
        }
    }
}

/** Cancel is the ghost default; the approve action is the sole red button. */
@Composable
private fun ConfirmationButton(
    label: String,
    danger: Boolean,
    onClick: () -> Unit,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(6.dp)
    Box(
        modifier = Modifier
            .clip(shape)
            .then(
                if (danger) {
                    Modifier.background(tokens.red)
                } else {
                    Modifier.border(1.dp, tokens.borderDefault, shape)
                },
            )
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 6.dp)
            .testTag(testTag),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (danger) tokens.bgCard else tokens.textMuted,
        )
    }
}
