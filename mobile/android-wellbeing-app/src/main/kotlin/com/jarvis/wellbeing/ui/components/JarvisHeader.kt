package com.jarvis.wellbeing.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.ui.bell.BellAffordance

/**
 * The shell's one header (#190): each tab's existing title on the left and the
 * bell on the right. The bell's badge and sheet live at shell level, so Chat,
 * Today and More can never disagree about the agenda.
 *
 * [title] is a slot rather than a string because the three screens keep their
 * own type treatment: Chat's wordmark, Today's `PageHead`, More's eyebrow +
 * heading.
 */
@Composable
fun JarvisHeader(
    badge: String?,
    onBellClick: () -> Unit,
    modifier: Modifier = Modifier,
    contentPadding: PaddingValues = PaddingValues(start = 22.dp, end = 22.dp, top = 8.dp, bottom = 10.dp),
    title: @Composable () -> Unit,
) {
    Row(
        modifier = modifier
            .fillMaxWidth()
            .padding(contentPadding),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Box(modifier = Modifier.weight(1f)) {
            title()
        }
        BellAffordance(badge = badge, onClick = onBellClick)
    }
}
