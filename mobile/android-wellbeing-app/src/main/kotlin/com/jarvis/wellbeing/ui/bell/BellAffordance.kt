package com.jarvis.wellbeing.ui.bell

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/**
 * The chat-header bell with a red count badge (web §5.1, mockup C3). The badge
 * is absent at zero pending; tapping opens the pending-suggestions sheet.
 */
@Composable
fun BellAffordance(
    badge: String?,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = modifier
            .size(34.dp)
            .clip(CircleShape)
            .selectable(selected = false, role = Role.Button, onClick = onClick)
            .testTag("chat_bell"),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = BellIcon,
            contentDescription =
                if (badge != null) "Pending suggestions, $badge" else "Pending suggestions",
            tint = tokens.textMuted,
            modifier = Modifier.size(19.dp),
        )
        if (badge != null) {
            Box(
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .offset(x = 2.dp, y = (-2).dp)
                    .size(15.dp)
                    .clip(CircleShape)
                    .background(tokens.red)
                    .testTag("chat_bell_badge"),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = badge,
                    style = MaterialTheme.typography.labelSmall,
                    color = Color.White,
                )
            }
        }
    }
}
