package com.jarvis.wellbeing.ui.coaching

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.coaching.CommitmentReason
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.coaching.DispositionPhase
import com.jarvis.wellbeing.data.coaching.SeedDispositionCard
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.TextOncardDark

/**
 * The native disposition card under the seeded check-back (#190/#191).
 *
 * It is app UI, not a View Component, and it never writes before the server
 * answers: `Kept` is one tap (only when the server allows it), `Moved` and
 * `Dropped` open the reason sheet, and the resolved line plus the server's next
 * step replace the actions once the disposition lands.
 */
@Composable
fun CoachingSeedDispositionCard(
    card: SeedDispositionCard,
    onDispose: (DispositionOutcome, CommitmentReason?, String?) -> Unit,
    onTalkItThrough: () -> Unit,
    onLater: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    var reasonFor by remember(card.commitmentId) { mutableStateOf<DispositionOutcome?>(null) }
    val shape = RoundedCornerShape(10.dp)
    val saving = card.phase == DispositionPhase.Saving

    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(shape)
            .background(tokens.bgCard)
            .border(1.dp, tokens.borderDefault, shape)
            .padding(horizontal = 14.dp, vertical = 12.dp)
            .testTag("coaching_seed_card"),
    ) {
        Text(
            text = "CHECK-BACK",
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textDim,
        )
        Spacer(Modifier.height(4.dp))
        Text(
            text = card.title,
            style = MaterialTheme.typography.titleMedium,
            color = tokens.textPrimary,
            modifier = Modifier.testTag("coaching_seed_title"),
        )
        card.timingLine?.let { line ->
            Spacer(Modifier.height(2.dp))
            Text(
                text = line,
                style = MaterialTheme.typography.labelMedium,
                color = tokens.textMuted,
            )
        }
        Spacer(Modifier.height(10.dp))

        if (card.phase == DispositionPhase.Saved) {
            card.resolvedLabel?.let { label ->
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelLarge,
                    color = tokens.gold,
                    modifier = Modifier.testTag("coaching_seed_resolved"),
                )
            }
            card.nextStep?.takeIf { it.isNotBlank() }?.let { step ->
                Spacer(Modifier.height(6.dp))
                Text(
                    text = step,
                    style = MaterialTheme.typography.bodyMedium,
                    color = tokens.textSecondary,
                    modifier = Modifier.testTag("coaching_seed_next_step"),
                )
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    CardAction(
                        label = "Talk it through",
                        filled = true,
                        enabled = true,
                        onClick = onTalkItThrough,
                        modifier = Modifier.testTag("coaching_seed_talk"),
                    )
                    CardAction(
                        label = "Later",
                        filled = false,
                        enabled = true,
                        onClick = onLater,
                        modifier = Modifier.testTag("coaching_seed_later"),
                    )
                }
            } ?: run {
                Spacer(Modifier.height(8.dp))
                CardAction(
                    label = "Later",
                    filled = false,
                    enabled = true,
                    onClick = onLater,
                    modifier = Modifier.testTag("coaching_seed_later"),
                )
            }
        } else {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                card.outcomes.forEach { outcome ->
                    CardAction(
                        label = outcome.label,
                        filled = outcome == DispositionOutcome.Done,
                        enabled = !saving,
                        onClick = {
                            if (outcome.requiresReason) {
                                reasonFor = outcome
                            } else {
                                onDispose(outcome, null, null)
                            }
                        },
                        modifier = Modifier.testTag("coaching_seed_${outcome.wire}"),
                    )
                }
            }
            if (saving) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "Saving…",
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textDim,
                    fontStyle = FontStyle.Italic,
                )
            }
            (card.error ?: card.nextStep)?.let { line ->
                Spacer(Modifier.height(6.dp))
                Text(
                    text = line,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textMuted,
                    fontStyle = FontStyle.Italic,
                    modifier = Modifier.testTag("coaching_seed_notice"),
                )
            }
        }
    }

    reasonFor?.let { outcome ->
        CoachingDispositionSheet(
            title = if (outcome == DispositionOutcome.Moved) {
                "Where did it move to?"
            } else {
                "Why is it dropped?"
            },
            pending = saving,
            error = card.error,
            onDismiss = { reasonFor = null },
            onSave = { reason, note ->
                reasonFor = null
                onDispose(outcome, reason, note)
            },
        )
    }
}

@Composable
private fun CardAction(
    label: String,
    filled: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = modifier
            .clip(JarvisPill)
            .background(if (filled && enabled) BgButtonPrimary else tokens.bgChip)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 8.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = when {
                !enabled -> tokens.textDisabled
                filled -> TextOncardDark
                else -> tokens.textMuted
            },
        )
    }
}
