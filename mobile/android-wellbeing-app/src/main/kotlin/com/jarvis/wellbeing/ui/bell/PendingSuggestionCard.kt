package com.jarvis.wellbeing.ui.bell

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.coaching.COACHING_CANDIDATE
import com.jarvis.wellbeing.data.coaching.COACHING_OFFER
import com.jarvis.wellbeing.data.coaching.CoachingCardState
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.coaching.coachingProvenance
import com.jarvis.wellbeing.data.coaching.coachingTypeLabel
import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import com.jarvis.wellbeing.data.conversation.formatTimeAgo
import com.jarvis.wellbeing.data.finance.financeBodyText
import com.jarvis.wellbeing.data.finance.isFinanceOpenType
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.TextOncardDark
import java.time.LocalDate

/**
 * One pending-suggestion card (web bell §5.4, mockup C3).
 *
 * Ordinary suggestions keep Approve/×. Coaching cards (#190) replace that pair
 * with `Resolve` / `Not now`: a check-back's body tap opens the seeded
 * conversation, and `Resolve` reveals the outcomes the server allows. `Done` is
 * one tap; `Dropped` hands off to the optional-reason sheet, which the host owns
 * so the sheet is never nested inside this one.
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
    today: LocalDate = LocalDate.now(),
    onSeed: () -> Unit = {},
    onResolveCoaching: (DispositionOutcome) -> Unit = {},
    onNotNow: () -> Unit = {},
) {
    val tokens = LocalJarvisTokens.current
    val cardShape = RoundedCornerShape(8.dp)
    val coaching = CoachingCardState.of(suggestion, today)
    // Money items are opened in the conversation, never approved (#536).
    val financeOpen = isFinanceOpenType(suggestion.type)
    var showOutcomes by remember(suggestion.id) { mutableStateOf(false) }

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
                    text = (coaching?.typeLabel ?: coachingTypeLabel(suggestion.type)).uppercase(),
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
                    text = " · ${cardSuffix(suggestion, nowMillis)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = tokens.textDim,
                )
            }
            Spacer(Modifier.height(4.dp))
            Text(
                text = if (financeOpen) financeBodyText(suggestion) else suggestion.bodyText,
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.textPrimary,
                modifier = Modifier
                    .fillMaxWidth()
                    .then(
                        if (coaching?.opensConversation == true || financeOpen) {
                            Modifier
                                .clickable(enabled = !resolving, role = Role.Button, onClick = onSeed)
                                .testTag("suggestion_open_${suggestion.id}")
                        } else {
                            Modifier
                        },
                    ),
            )
            coaching?.contextLine?.let { line ->
                Spacer(Modifier.height(3.dp))
                Text(
                    text = line,
                    style = MaterialTheme.typography.labelMedium,
                    color = tokens.textMuted,
                    modifier = Modifier.testTag("suggestion_timing_${suggestion.id}"),
                )
            }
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
            if (financeOpen) {
                // The answers (Keep / Cancel / Not now ...) live in the opened
                // conversation, so the card offers one action and no Approve.
                BellButton(
                    label = "Open",
                    filled = true,
                    enabled = !resolving,
                    onClick = onSeed,
                    modifier = Modifier.testTag("suggestion_resolve_${suggestion.id}"),
                )
            } else if (coaching == null) {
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
            } else {
                if (showOutcomes && coaching.outcomes.isNotEmpty()) {
                    Row(
                        modifier = Modifier.testTag("suggestion_outcomes_${suggestion.id}"),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        coaching.outcomes.forEachIndexed { index, outcome ->
                            if (index > 0) Spacer(Modifier.width(6.dp))
                            BellButton(
                                label = outcome.label,
                                filled = outcome == DispositionOutcome.Done,
                                enabled = !resolving,
                                onClick = { onResolveCoaching(outcome) },
                                modifier = Modifier.testTag(
                                    "suggestion_outcome_${outcome.wire}_${suggestion.id}",
                                ),
                            )
                        }
                    }
                } else {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (coaching.outcomes.isNotEmpty()) {
                            BellButton(
                                label = "Resolve",
                                filled = true,
                                enabled = !resolving,
                                onClick = { showOutcomes = true },
                                modifier = Modifier.testTag("suggestion_resolve_${suggestion.id}"),
                            )
                            Spacer(Modifier.width(8.dp))
                        } else if (coaching.opensConversation) {
                            BellButton(
                                label = "Open",
                                filled = true,
                                enabled = !resolving,
                                onClick = onSeed,
                                modifier = Modifier.testTag("suggestion_resolve_${suggestion.id}"),
                            )
                            Spacer(Modifier.width(8.dp))
                        } else {
                            BellButton(
                                label = when (suggestion.type) {
                                    COACHING_CANDIDATE -> "Add task"
                                    COACHING_OFFER -> "Talk it through"
                                    else -> "Approve"
                                },
                                filled = true,
                                enabled = !resolving,
                                onClick = onApprove,
                                modifier = Modifier.testTag("suggestion_approve_${suggestion.id}"),
                            )
                            Spacer(Modifier.width(8.dp))
                        }
                        BellButton(
                            label = "Not now",
                            filled = false,
                            enabled = !resolving,
                            onClick = onNotNow,
                            modifier = Modifier.testTag("suggestion_not_now_${suggestion.id}"),
                        )
                    }
                }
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
        text = "Nothing waiting",
        style = MaterialTheme.typography.bodyMedium,
        color = tokens.textDim,
        textAlign = TextAlign.Center,
        modifier = modifier
            .fillMaxWidth()
            .padding(vertical = 32.dp)
            .testTag("suggestions_empty"),
    )
}

/** The quiet line a failed bell write raises; the card stays where it was. */
@Composable
fun BellNotice(text: String, modifier: Modifier = Modifier) {
    val tokens = LocalJarvisTokens.current
    Text(
        text = text,
        style = MaterialTheme.typography.bodySmall,
        color = tokens.textMuted,
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = 2.dp, vertical = 6.dp)
            .testTag("bell_notice"),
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
            .padding(horizontal = 12.dp, vertical = 7.dp),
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

/**
 * The metadata tail after the eyebrow: provenance first, then the age. An
 * ordinary suggestion keeps the existing `from journal · 2m ago` shape.
 */
private fun cardSuffix(suggestion: PendingSuggestion, nowMillis: Long): String {
    val parts = mutableListOf<String>()
    coachingProvenance(suggestion.type, suggestion.inputSourceId)?.let(parts::add)
    parts += formatTimeAgo(suggestion.createdAt, nowMillis)
    return parts.joinToString(" · ")
}
