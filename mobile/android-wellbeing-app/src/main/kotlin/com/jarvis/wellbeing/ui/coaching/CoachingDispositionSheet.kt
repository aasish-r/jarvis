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
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextFieldDefaults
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
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.coaching.DispositionReason
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.Scrim
import com.jarvis.wellbeing.ui.theme.TextOncardDark

/**
 * The eight-reason picker (#191), mirroring the web `ReasonSheet`.
 *
 * Eight rows in the design record's §5.11 order, no default selection, and
 * backing out writes nothing: a non-done outcome without a reason is not a
 * resolution, so `Save` cannot submit one. The note is optional and is the
 * user's own words.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CoachingDispositionSheet(
    title: String,
    pending: Boolean,
    onDismiss: () -> Unit,
    onSave: (DispositionReason, String?) -> Unit,
    modifier: Modifier = Modifier,
    error: String? = null,
) {
    val tokens = LocalJarvisTokens.current
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    var selected by remember { mutableStateOf<DispositionReason?>(null) }
    var note by remember { mutableStateOf("") }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = tokens.bgCard,
        scrimColor = Scrim,
        shape = RoundedCornerShape(topStart = 14.dp, topEnd = 14.dp),
        modifier = modifier.testTag("reason_sheet"),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .heightIn(max = 620.dp)
                .verticalScroll(rememberScrollState())
                .padding(bottom = 20.dp),
        ) {
            Text(
                text = "WHY",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = title,
                style = MaterialTheme.typography.headlineSmall,
                color = tokens.textPrimary,
            )
            Spacer(Modifier.height(12.dp))
            DispositionReason.all.forEach { reason ->
                ReasonRow(
                    reason = reason,
                    selected = selected == reason,
                    enabled = !pending,
                    onClick = { selected = reason },
                )
                Spacer(Modifier.height(6.dp))
            }
            Spacer(Modifier.height(10.dp))
            Text(
                text = "Anything else? (optional)",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textMuted,
            )
            Spacer(Modifier.height(6.dp))
            OutlinedTextField(
                value = note,
                onValueChange = { note = it },
                enabled = !pending,
                minLines = 2,
                maxLines = 4,
                keyboardOptions = KeyboardOptions(
                    capitalization = KeyboardCapitalization.Sentences,
                ),
                colors = TextFieldDefaults.colors(
                    focusedContainerColor = tokens.bgEdit,
                    unfocusedContainerColor = tokens.bgEdit,
                    focusedTextColor = tokens.textPrimary,
                    unfocusedTextColor = tokens.textPrimary,
                    focusedIndicatorColor = tokens.borderFocus,
                    unfocusedIndicatorColor = tokens.borderDefault,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .testTag("reason_note"),
            )
            error?.let { message ->
                Spacer(Modifier.height(8.dp))
                Text(
                    text = message,
                    style = MaterialTheme.typography.bodySmall,
                    color = tokens.textMuted,
                    fontStyle = FontStyle.Italic,
                    modifier = Modifier.testTag("reason_error"),
                )
            }
            Spacer(Modifier.height(14.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.End,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                SheetButton(
                    label = "Cancel",
                    filled = false,
                    enabled = !pending,
                    onClick = onDismiss,
                    modifier = Modifier.testTag("reason_cancel"),
                )
                Spacer(Modifier.width(8.dp))
                SheetButton(
                    label = "Save",
                    filled = true,
                    enabled = selected != null && !pending,
                    onClick = {
                        val reason = selected ?: return@SheetButton
                        onSave(reason, note.trim().ifEmpty { null })
                    },
                    modifier = Modifier.testTag("reason_save"),
                )
            }
        }
    }
}

@Composable
private fun ReasonRow(
    reason: DispositionReason,
    selected: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(6.dp)
    val (bg, border) = when {
        selected -> tokens.goldPale to tokens.borderFocus
        else -> tokens.bgCard to tokens.borderDefault
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(bg)
            .border(1.dp, border, shape)
            .clickable(enabled = enabled, role = Role.RadioButton, onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 9.dp)
            .testTag("reason_${reason.wire}"),
    ) {
        Text(
            text = reason.label,
            style = MaterialTheme.typography.bodyMedium,
            color = if (enabled) tokens.textPrimary else tokens.textDisabled,
        )
        Text(
            text = reason.meaning,
            style = MaterialTheme.typography.bodySmall,
            color = tokens.textMuted,
        )
    }
}

@Composable
private fun SheetButton(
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
            .padding(horizontal = 16.dp, vertical = 9.dp),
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
