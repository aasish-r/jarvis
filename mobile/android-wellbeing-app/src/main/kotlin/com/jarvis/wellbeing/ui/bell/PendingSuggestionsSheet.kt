package com.jarvis.wellbeing.ui.bell

import androidx.compose.foundation.background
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
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.Scrim
import java.time.LocalDate

/**
 * The bell is the agenda (#190): a modal sheet over the current tab with the
 * shell's one ordered list. A check-back's body tap seeds the conversation and
 * moves to Chat; `Resolve` stays here, `Done` one tap, `Dropped` hands off to
 * the shell's optional-reason sheet.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PendingSuggestionsSheet(
    suggestions: List<PendingSuggestion>,
    nowMillis: Long,
    resolving: Set<String>,
    onApprove: (String) -> Unit,
    onDismiss: (String) -> Unit,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
    today: LocalDate = LocalDate.now(),
    notice: String? = null,
    nextStep: String? = null,
    onSeed: (PendingSuggestion) -> Unit = {},
    onResolveCoaching: (PendingSuggestion, DispositionOutcome) -> Unit = { _, _ -> },
    onNotNow: (PendingSuggestion) -> Unit = {},
    onTalkItThrough: () -> Unit = {},
    onLater: () -> Unit = {},
) {
    val tokens = LocalJarvisTokens.current
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    ModalBottomSheet(
        onDismissRequest = onClose,
        sheetState = sheetState,
        containerColor = tokens.bgCard,
        scrimColor = Scrim,
        shape = RoundedCornerShape(topStart = 14.dp, topEnd = 14.dp),
        dragHandle = {
            Box(
                modifier = Modifier
                    .padding(top = 6.dp, bottom = 10.dp)
                    .width(34.dp)
                    .height(4.dp)
                    .clip(RoundedCornerShape(2.dp))
                    .background(tokens.textDisabled),
            )
        },
        modifier = modifier.testTag("pending_suggestions_sheet"),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp)
                .heightIn(max = 560.dp)
                .verticalScroll(rememberScrollState())
                .padding(bottom = 16.dp),
        ) {
            SheetHeader(count = suggestions.size)
            notice?.let { BellNotice(it) }
            nextStep?.let {
                NextStepStrip(text = it, onTalkItThrough = onTalkItThrough, onLater = onLater)
            }
            if (suggestions.isEmpty()) {
                PendingSuggestionsEmpty()
            } else {
                suggestions.forEachIndexed { index, suggestion ->
                    PendingSuggestionCard(
                        suggestion = suggestion,
                        nowMillis = nowMillis,
                        resolving = suggestion.id in resolving,
                        isLast = index == suggestions.lastIndex,
                        today = today,
                        onApprove = { onApprove(suggestion.id) },
                        onDismiss = { onDismiss(suggestion.id) },
                        onSeed = { onSeed(suggestion) },
                        onResolveCoaching = { outcome ->
                            onResolveCoaching(suggestion, outcome)
                        },
                        onNotNow = { onNotNow(suggestion) },
                    )
                }
            }
        }
    }
}

@Composable
private fun NextStepStrip(
    text: String,
    onTalkItThrough: () -> Unit,
    onLater: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("bell_next_step"),
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textSecondary,
        )
        Spacer(Modifier.height(6.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SheetTextAction(
                label = "Talk it through",
                onClick = onTalkItThrough,
                modifier = Modifier.testTag("bell_talk"),
            )
            SheetTextAction(
                label = "Later",
                onClick = onLater,
                modifier = Modifier.testTag("bell_later"),
            )
        }
        Spacer(Modifier.height(4.dp))
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(tokens.borderSubtle),
        )
    }
}

@Composable
private fun SheetTextAction(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Text(
        text = label,
        style = MaterialTheme.typography.labelLarge,
        color = tokens.gold,
        modifier = modifier
            .clip(RoundedCornerShape(6.dp))
            .selectable(selected = false, role = Role.Button, onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 6.dp),
    )
}

@Composable
private fun SheetHeader(count: Int) {    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(
            text = "Agenda",
            style = MaterialTheme.typography.headlineSmall,
            color = tokens.textPrimary,
        )
        Text(
            text = count.toString(),
            style = MaterialTheme.typography.labelMedium,
            color = tokens.textDim,
        )
    }
    Spacer(Modifier.height(1.dp))
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .height(1.dp)
            .background(tokens.borderSubtle),
    )
}
