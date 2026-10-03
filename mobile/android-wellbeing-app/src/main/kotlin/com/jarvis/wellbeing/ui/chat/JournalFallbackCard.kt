package com.jarvis.wellbeing.ui.chat

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.conversation.JournalFallback
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/**
 * The no-loss journal fallback (#138): when a Conversation turn matched no
 * Capability, its text is preserved and offered as a journal entry, so a message
 * is never silently dropped (ADR-0004).
 *
 * The card sits above the composer like the error row: a quiet assistant-styled
 * card with the preserved text, a clear "Save to journal" action, and a quiet
 * "Not now" dismissal. Every color, shape, and type size comes from
 * [LocalJarvisTokens] and the Material type scale — no raw values.
 */
@Composable
internal fun JournalFallbackCard(
    fallback: JournalFallback,
    onAccept: () -> Unit,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = modifier
            .fillMaxWidth()
            .background(tokens.bgCard)
            .padding(horizontal = 16.dp, vertical = 10.dp)
            .testTag("chat_journal_fallback"),
    ) {
        Text(
            text = fallback.prompt,
            style = MaterialTheme.typography.labelLarge,
            color = tokens.textPrimary,
            modifier = Modifier.testTag("chat_journal_fallback_prompt"),
        )
        Text(
            text = fallback.message,
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textMuted,
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 4.dp)
                .testTag("chat_journal_fallback_text"),
        )
        when (fallback.state) {
            JournalFallback.State.Saved -> Row(
                modifier = Modifier.padding(top = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                JournalFallbackButton(
                    label = "Done",
                    primary = false,
                    onClick = onDismiss,
                    testTag = "chat_journal_fallback_done",
                )
            }

            JournalFallback.State.Saving -> Unit

            JournalFallback.State.Offered, JournalFallback.State.Failed -> Row(
                modifier = Modifier.padding(top = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                JournalFallbackButton(
                    label = if (fallback.canRetry) "Try again" else "Save to journal",
                    primary = true,
                    onClick = onAccept,
                    testTag = "chat_journal_fallback_accept",
                )
                JournalFallbackButton(
                    label = "Not now",
                    primary = false,
                    onClick = onDismiss,
                    testTag = "chat_journal_fallback_dismiss",
                )
            }

            JournalFallback.State.Dismissed -> Unit
        }
    }
}

/** A dark primary action or a quiet ghost dismissal, matching the design system. */
@Composable
private fun JournalFallbackButton(
    label: String,
    primary: Boolean,
    onClick: () -> Unit,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    val shape = MaterialTheme.shapes.large
    Box(
        modifier = Modifier
            .clip(shape)
            .then(
                if (primary) {
                    Modifier.background(tokens.textPrimary)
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
            color = if (primary) tokens.bgCard else tokens.textMuted,
        )
    }
}
