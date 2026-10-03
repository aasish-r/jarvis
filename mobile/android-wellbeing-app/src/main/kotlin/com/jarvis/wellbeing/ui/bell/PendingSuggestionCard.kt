package com.jarvis.wellbeing.ui.bell

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.TextOncardDark

/**
 * One pending-suggestion card (web bell §5.4, mockup C3): a micro metadata row,
 * the task body as the card's text, an optional gold goal link, and
 * Approve (dark) + dismiss (✕). High priority keeps its red label and a 3 px red
 * left border; everything else is the flat card.
 */
@Composable
fun PendingSuggestionCard(
    suggestion: PendingSuggestion,
    nowMillis: Long,
    resolving: Boolean,
    onApprove: () -> Unit,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
    isLast: Boolean = false,
) {
    val tokens = LocalJarvisTokens.current
    val cardShape = RoundedCornerShape(8.dp)

    Row(modifier = modifier.fillMaxWidth()) {
        // High priority gets the 3 px red left border (web §5.4).
        if (suggestion.isHighPriority) {
            Box(
                modifier = Modifier
                    .width(3.dp)
                    .height(72.dp)
                    .background(tokens.red),
            )
            Spacer(Modifier.width(10.dp))
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .padding(vertical = 11.dp)
                .clip(cardShape)
                .testTag("suggestion_${suggestion.id}"),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = suggestion.type.uppercase(),
                    style = MaterialTheme.typography.labelSmall,
                    color = tokens.textDim,
                )
                if (suggestion.isHighPriority) {
                    Text(
                        text = "High priority",
                        style = MaterialTheme.typography.labelSmall,
                        color = tokens.red,
                        modifier = Modifier
                            .padding(start = 8.dp)
                            .testTag("suggestion_high_${suggestion.id}"),
                    )
                }
                Text(
                    text = " · ${suggestion.metadataSuffix(nowMillis)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = tokens.textDim,
                )
            }
            Spacer(Modifier.height(4.dp))
            Text(
                text = suggestion.bodyText,
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.textPrimary,
            )
            suggestion.goalLink?.let { goal ->
                Spacer(Modifier.height(3.dp))
                Text(
                    text = "↳ linked to $goal",
                    style = MaterialTheme.typography.labelLarge,
                    color = tokens.gold,
                    modifier = Modifier.testTag("suggestion_goal_${suggestion.id}"),
                )
            }
            Spacer(Modifier.height(9.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                BellButton(
                    label = "Approve",
                    filled = true,
                    enabled = !resolving,
                    onClick = onApprove,
                    modifier = Modifier.testTag("suggestion_approve_${suggestion.id}"),
                )
                Spacer(Modifier.width(8.dp))
                BellIconButton(
                    icon = DismissIcon,
                    contentDescription = "Dismiss suggestion",
                    enabled = !resolving,
                    onClick = onDismiss,
                    modifier = Modifier.testTag("suggestion_dismiss_${suggestion.id}"),
                )
            }
        }
    }
    if (!isLast) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(tokens.borderSubtle),
        )
    }
}

/** Empty feed state (web §5.7): dim, italic, no illustration. */
@Composable
fun PendingSuggestionsEmpty(modifier: Modifier = Modifier) {
    val tokens = LocalJarvisTokens.current
    Text(
        text = "No pending suggestions",
        style = MaterialTheme.typography.bodyMedium,
        color = tokens.textDim,
        textAlign = TextAlign.Center,
        modifier = modifier
            .fillMaxWidth()
            .padding(vertical = 32.dp)
            .testTag("suggestions_empty"),
    )
}

@Composable
private fun BellButton(
    label: String,
    filled: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(6.dp)
    val container = if (filled) BgButtonPrimary else Color.Transparent
    val textColor = if (filled) TextOncardDark else tokens.textMuted
    Box(
        modifier = modifier
            .clip(shape)
            .background(container)
            .selectable(selected = false, role = Role.Button, enabled = enabled, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 7.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) textColor else tokens.textDisabled,
        )
    }
}

@Composable
private fun BellIconButton(
    icon: ImageVector,
    contentDescription: String,
    enabled: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(6.dp)
    Box(
        modifier = modifier
            .clip(shape)
            .background(Color.Transparent)
            .selectable(selected = false, role = Role.Button, enabled = enabled, onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 7.dp),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = contentDescription,
            tint = if (enabled) tokens.textMuted else tokens.textDisabled,
            modifier = Modifier.size(12.dp),
        )
    }
}

private fun PendingSuggestion.metadataSuffix(nowMillis: Long): String {
    // metadataRow is "TYPE · from journal · 2m ago"; the type is rendered above,
    // so the card shows only the tail after the first separator.
    val row = metadataRow(nowMillis)
    return row.substringAfter(" · ", row)
}
