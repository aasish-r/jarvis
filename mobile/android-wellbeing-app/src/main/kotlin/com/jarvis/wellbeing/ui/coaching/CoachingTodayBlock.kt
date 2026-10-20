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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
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
import com.jarvis.wellbeing.data.coaching.CoachingDayItem
import com.jarvis.wellbeing.data.coaching.CoachingDigest
import com.jarvis.wellbeing.data.coaching.CoachingDigestItem
import com.jarvis.wellbeing.data.coaching.CoachingTodayState
import com.jarvis.wellbeing.data.coaching.DayLineDisplay
import com.jarvis.wellbeing.data.coaching.DayLineRules
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.coaching.DispositionRefType
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.Scrim
import com.jarvis.wellbeing.ui.theme.TextOncardDark
import java.time.LocalDate
import java.time.OffsetDateTime

/** What the reason sheet is being opened for: a day item or a digest answer. */
sealed interface CoachingReasonTarget {
    val outcome: DispositionOutcome
    val title: String

    data class Item(
        val refType: DispositionRefType,
        val refId: String,
        override val outcome: DispositionOutcome,
        override val title: String,
    ) : CoachingReasonTarget

    data class Digest(
        val itemId: String,
        override val outcome: DispositionOutcome,
        override val title: String,
    ) : CoachingReasonTarget
}

/** The quiet next-step line a disposition's reason selects. */
data class CoachingNextStep(val text: String)

/**
 * Today's one coaching block (#191/#200): the day line first, then the items
 * still needing a decision, then the digest row once it exists. No card around
 * the day line and no drill-down anywhere; the only way out is the seed's move
 * to Chat, which the host owns.
 */
@Composable
fun CoachingTodayBlock(
    state: CoachingTodayState,
    today: LocalDate,
    now: OffsetDateTime,
    busyRef: String?,
    notice: String?,
    nextStep: CoachingNextStep?,
    onKept: (CoachingDayItem) -> Unit,
    onReason: (CoachingReasonTarget) -> Unit,
    onDigestKept: (CoachingDigestItem) -> Unit,
    onTalkItThrough: () -> Unit,
    onLater: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    if (state !is CoachingTodayState.Ready) return
    val snapshot = state.snapshot
    val actionsEnabled = !state.offline && !state.fromCache
    val dayLine = DayLineRules.display(snapshot.dayLine, today, now)
    var digestOpen by remember(snapshot.date, snapshot.digest.items) { mutableStateOf(false) }

    Column(
        modifier = modifier
            .fillMaxWidth()
            .testTag("coaching_today"),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        dayLine?.let { CoachingDayLineRow(it) }

        if (state.fromCache) {
            Text(
                text = if (state.offline) {
                    "Offline — showing the coaching from earlier today. Reconnect to answer."
                } else {
                    "Showing coaching from earlier today. It couldn't be refreshed."
                },
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textMuted,
                fontStyle = FontStyle.Italic,
                modifier = Modifier
                    .padding(horizontal = 6.dp)
                    .testTag("coaching_offline_notice"),
            )
        }
        notice?.let { line ->
            Text(
                text = line,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textMuted,
                fontStyle = FontStyle.Italic,
                modifier = Modifier
                    .padding(horizontal = 6.dp)
                    .testTag("coaching_notice"),
            )
        }

        val items = snapshot.unresolved
        if (items.isNotEmpty()) {
            Text(
                text = "NEEDS A DECISION",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
                modifier = Modifier.padding(start = 2.dp, end = 2.dp, top = 4.dp),
            )
            items.forEach { item ->
                CoachingDayItemRow(
                    item = item,
                    enabled = actionsEnabled && item.canDispose,
                    busy = busyRef == "${item.refType?.wire}:${item.refId}",
                    onKept = { onKept(item) },
                    onReason = { outcome ->
                        val refType = item.refType ?: return@CoachingDayItemRow
                        onReason(
                            CoachingReasonTarget.Item(
                                refType = refType,
                                refId = item.refId,
                                outcome = outcome,
                                title = item.title,
                            ),
                        )
                    },
                )
            }
        }

        if (snapshot.digest.items.isNotEmpty()) {
            DigestRow(
                digest = snapshot.digest,
                onClick = { digestOpen = true },
            )
        }

        nextStep?.let { step ->
            NextStepRow(
                text = step.text,
                onTalkItThrough = onTalkItThrough,
                onLater = onLater,
            )
        }
    }

    if (digestOpen) {
        DigestSheet(
            digest = snapshot.digest,
            enabled = actionsEnabled,
            onDismiss = { digestOpen = false },
            onKept = { item ->
                digestOpen = false
                onDigestKept(item)
            },
            onReason = { item, outcome ->
                digestOpen = false
                onReason(
                    CoachingReasonTarget.Digest(
                        itemId = item.id,
                        outcome = outcome,
                        title = item.statement,
                    ),
                )
            },
        )
    }
}

/** The day line: one quiet row, no card, never clickable (#200). */
@Composable
fun CoachingDayLineRow(display: DayLineDisplay, modifier: Modifier = Modifier) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = 6.dp, vertical = 2.dp)
            .testTag("coaching_day_line"),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = display.text,
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textMuted,
        )
        display.asOfLabel?.let { label ->
            Text(
                text = " · $label",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
            )
        }
    }
}

@Composable
private fun CoachingDayItemRow(
    item: CoachingDayItem,
    enabled: Boolean,
    busy: Boolean,
    onKept: () -> Unit,
    onReason: (DispositionOutcome) -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(8.dp)
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(tokens.bgCard)
            .border(1.dp, tokens.borderDefault, shape)
            .padding(horizontal = 14.dp, vertical = 12.dp)
            .testTag("coaching_item_${item.refId}"),
    ) {
        Text(
            text = item.title,
            style = MaterialTheme.typography.titleMedium,
            color = tokens.textPrimary,
        )
        Spacer(Modifier.height(2.dp))
        Text(
            text = item.detailLine(),
            style = MaterialTheme.typography.labelMedium,
            color = tokens.textMuted,
        )
        Spacer(Modifier.height(9.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            CoachingAction(
                label = "Kept",
                filled = true,
                enabled = enabled && !busy,
                onClick = onKept,
                modifier = Modifier.testTag("coaching_item_kept_${item.refId}"),
            )
            CoachingAction(
                label = "Moved",
                filled = false,
                enabled = enabled && !busy,
                onClick = { onReason(DispositionOutcome.Moved) },
                modifier = Modifier.testTag("coaching_item_moved_${item.refId}"),
            )
            CoachingAction(
                label = "Dropped",
                filled = false,
                enabled = enabled && !busy,
                onClick = { onReason(DispositionOutcome.Dropped) },
                modifier = Modifier.testTag("coaching_item_dropped_${item.refId}"),
            )
        }
    }
}

@Composable
private fun DigestRow(digest: CoachingDigest, onClick: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(8.dp)
    val waiting = digest.pending.size
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(tokens.bgCard)
            .border(1.dp, tokens.borderDefault, shape)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 11.dp)
            .testTag("coaching_digest_row"),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = "Noticed today",
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textPrimary,
        )
        Text(
            text = if (waiting > 0) "$waiting to answer" else "Review",
            style = MaterialTheme.typography.labelMedium,
            color = tokens.textMuted,
        )
    }
}

@Composable
private fun NextStepRow(
    text: String,
    onTalkItThrough: () -> Unit,
    onLater: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 6.dp, vertical = 2.dp)
            .testTag("coaching_next_step"),
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textSecondary,
        )
        Spacer(Modifier.height(6.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            CoachingAction(
                label = "Talk it through",
                filled = false,
                enabled = true,
                onClick = onTalkItThrough,
                modifier = Modifier.testTag("coaching_talk"),
            )
            CoachingAction(
                label = "Later",
                filled = false,
                enabled = true,
                onClick = onLater,
                modifier = Modifier.testTag("coaching_later"),
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DigestSheet(
    digest: CoachingDigest,
    enabled: Boolean,
    onDismiss: () -> Unit,
    onKept: (CoachingDigestItem) -> Unit,
    onReason: (CoachingDigestItem, DispositionOutcome) -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = tokens.bgCard,
        scrimColor = Scrim,
        shape = RoundedCornerShape(topStart = 14.dp, topEnd = 14.dp),
        modifier = Modifier.testTag("coaching_digest_sheet"),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .heightIn(max = 560.dp)
                .verticalScroll(rememberScrollState())
                .padding(bottom = 20.dp),
        ) {
            Text(
                text = "NOTICED TODAY",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = "What the day showed",
                style = MaterialTheme.typography.headlineSmall,
                color = tokens.textPrimary,
            )
            Spacer(Modifier.height(12.dp))
            digest.visible.forEachIndexed { index, item ->
                if (index > 0) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(1.dp)
                            .background(tokens.borderSubtle),
                    )
                }
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 10.dp)
                        .testTag("coaching_digest_item_${item.id}"),
                ) {
                    Text(
                        text = item.statement,
                        style = MaterialTheme.typography.bodyMedium,
                        color = tokens.textPrimary,
                    )
                    if (item.question.isNotBlank()) {
                        Text(
                            text = item.question,
                            style = MaterialTheme.typography.bodySmall,
                            color = tokens.textMuted,
                        )
                    }
                    item.carriedFrom?.let { day ->
                        Text(
                            text = "Carried over from $day. This is its last day.",
                            style = MaterialTheme.typography.bodySmall,
                            color = tokens.textDim,
                        )
                    }
                    if (item.isPending) {
                        Spacer(Modifier.height(6.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            CoachingAction(
                                label = "Kept",
                                filled = true,
                                enabled = enabled,
                                onClick = { onKept(item) },
                                modifier = Modifier.testTag("coaching_digest_kept_${item.id}"),
                            )
                            CoachingAction(
                                label = "Moved",
                                filled = false,
                                enabled = enabled,
                                onClick = { onReason(item, DispositionOutcome.Moved) },
                                modifier = Modifier.testTag("coaching_digest_moved_${item.id}"),
                            )
                            CoachingAction(
                                label = "Dropped",
                                filled = false,
                                enabled = enabled,
                                onClick = { onReason(item, DispositionOutcome.Dropped) },
                                modifier = Modifier.testTag("coaching_digest_dropped_${item.id}"),
                            )
                        }
                    } else {
                        item.answerReason?.let { reason ->
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = reason.label,
                                style = MaterialTheme.typography.labelMedium,
                                color = tokens.gold,
                            )
                        }
                    }
                }
            }
            Spacer(Modifier.height(8.dp))
            CoachingAction(
                label = "Close",
                filled = false,
                enabled = true,
                onClick = onDismiss,
                modifier = Modifier.testTag("coaching_digest_close"),
            )
        }
    }
}

@Composable
private fun CoachingAction(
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
            .padding(horizontal = 13.dp, vertical = 7.dp),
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
