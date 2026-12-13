package com.jarvis.wellbeing.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/** What the header's running-Focus chip shows; null hides the chip. */
data class FocusChipState(
    val elapsed: String,
    val title: String,
    val finishing: Boolean = false,
)

/**
 * The shell's one header (#577, mocks `final-PhoneChat` / `final-PhoneToday`):
 * the tab's page title on the left, the device-settings avatar on the right,
 * and, while a Focus session runs, the one chip "● Focusing mm:ss · Finish"
 * under them on every tab (G5). There is no bell on the phone.
 */
@Composable
fun JarvisHeader(
    title: String,
    large: Boolean,
    avatarLetter: String,
    onOpenSettings: () -> Unit,
    focus: FocusChipState?,
    onFinishFocus: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = modifier
            .fillMaxWidth()
            .background(tokens.bgPage)
            .statusBarsPadding()
            .padding(start = 20.dp, end = 16.dp, top = 16.dp, bottom = 4.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = title,
                style = if (large) {
                    MaterialTheme.typography.displayLarge
                } else {
                    MaterialTheme.typography.headlineLarge
                },
                color = tokens.textPrimary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier
                    .weight(1f)
                    .testTag("header_title"),
            )
            Box(
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .border(1.dp, tokens.textMuted, CircleShape)
                    .clickable(role = Role.Button, onClick = onOpenSettings)
                    .semantics { contentDescription = "Device settings" }
                    .testTag("header_avatar"),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = avatarLetter,
                    style = MaterialTheme.typography.bodyLarge.copy(fontWeight = FontWeight.SemiBold),
                    color = tokens.umber,
                )
            }
        }
        if (focus != null) {
            Spacer(Modifier.size(8.dp))
            FocusChip(state = focus, onFinish = onFinishFocus)
        }
    }
}

/** "● Focusing 42:00 <title> · Finish" — the only Finish on the phone. */
@Composable
private fun FocusChip(state: FocusChipState, onFinish: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 56.dp)
            .clip(RoundedCornerShape(28.dp))
            .background(tokens.bgChip)
            .padding(start = 16.dp, end = 4.dp, top = 4.dp, bottom = 4.dp)
            .testTag("focus_chip"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Box(
            modifier = Modifier
                .size(8.dp)
                .clip(CircleShape)
                .background(tokens.goldFill),
        )
        Text(
            text = buildAnnotatedString {
                withStyle(SpanStyle(fontWeight = FontWeight.Medium)) { append("Focusing ") }
                withStyle(SpanStyle(color = tokens.umber, fontWeight = FontWeight.SemiBold)) {
                    append(state.elapsed)
                }
                if (state.title.isNotBlank()) {
                    withStyle(SpanStyle(color = tokens.textSecondary)) { append(" ${state.title}") }
                }
            },
            style = MaterialTheme.typography.bodyLarge,
            color = tokens.textPrimary,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier
                .weight(1f)
                .testTag("focus_chip_label"),
        )
        Box(
            modifier = Modifier
                .heightIn(min = 48.dp)
                .clip(RoundedCornerShape(24.dp))
                .border(1.dp, tokens.umber, RoundedCornerShape(24.dp))
                .clickable(
                    enabled = !state.finishing,
                    role = Role.Button,
                    onClick = onFinish,
                )
                .padding(horizontal = 20.dp)
                .testTag("focus_chip_finish"),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = if (state.finishing) "Finishing…" else "Finish",
                style = MaterialTheme.typography.labelLarge,
                color = tokens.umber,
            )
        }
        Spacer(Modifier.width(0.dp))
    }
}
