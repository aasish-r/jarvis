package com.jarvis.wellbeing.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/**
 * Shared shell for the #123 placeholder destinations. Each tab renders its own
 * eyebrow + heading so a tester install is obviously the new Compose shell;
 * real content lands in #126/#128/#129.
 */
@Composable
fun JarvisPlaceholderScreen(
    eyebrow: String,
    heading: String,
    body: String,
    screenTag: String,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = modifier
            .fillMaxSize()
            .background(tokens.bgPage)
            .padding(horizontal = 24.dp, vertical = 32.dp),
    ) {
        Text(
            text = eyebrow.uppercase(),
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textMuted,
        )
        Spacer(Modifier.height(10.dp))
        Text(
            text = heading,
            style = MaterialTheme.typography.headlineMedium,
            color = tokens.textPrimary,
        )
        Spacer(Modifier.height(12.dp))
        Text(
            text = body,
            style = MaterialTheme.typography.bodyLarge,
            color = tokens.textSecondary,
        )
        Spacer(Modifier.height(28.dp))
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .background(tokens.bgCard, RoundedCornerShape(8.dp))
                .border(1.dp, tokens.borderDefault, RoundedCornerShape(8.dp))
                .padding(20.dp)
                .testTag(screenTag),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = "$heading is coming soon.",
                style = MaterialTheme.typography.bodyMedium,
                color = tokens.textDim,
                textAlign = TextAlign.Center,
            )
        }
    }
}
