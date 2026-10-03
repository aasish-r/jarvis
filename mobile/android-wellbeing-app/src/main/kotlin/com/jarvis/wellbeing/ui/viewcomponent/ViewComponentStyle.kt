package com.jarvis.wellbeing.ui.viewcomponent

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.ui.theme.BgEdit
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/**
 * Shared card chrome for the native View Components (ADR-0030, mockup
 * A1/B4/B5). The web AI card is a 3 px accent left border on #fffdf9 paper; the
 * flat default card is the quiet fallback. Every color and size comes from
 * [LocalJarvisTokens] and the Material theme type scale — no raw values.
 */
internal object ViewComponentStyle {
    val CardShape = RoundedCornerShape(10.dp)

    /** The narrow form a card takes inside an assistant turn (mockup A1). */
    val CardWidth = 320.dp
}

/** The eyebrow that labels a card: `TASKS · 5 DUE TODAY` (mockup A1). */
@Composable
internal fun ViewComponentEyebrow(text: String, color: Color? = null) {
    val tokens = LocalJarvisTokens.current
    Text(
        text = text.uppercase(),
        style = MaterialTheme.typography.labelSmall,
        color = color ?: tokens.textDim,
    )
}

/**
 * A View Component card body. [accent] draws the 3 px left border the web uses
 * for an AI card (gold) or a high-priority destructive card (red); null is the
 * flat fallback card.
 */
@Composable
internal fun ViewComponentCard(
    accent: Color?,
    modifier: Modifier = Modifier,
    onPaper: Boolean = false,
    contentPadding: PaddingValues = PaddingValues(horizontal = 14.dp, vertical = 12.dp),
    content: @Composable ColumnScope.() -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = modifier
            .widthIn(max = ViewComponentStyle.CardWidth)
            .fillMaxWidth()
            .height(IntrinsicSize.Min)
            .clip(ViewComponentStyle.CardShape)
            .background(if (onPaper) BgEdit else tokens.bgCard)
            .border(1.dp, tokens.borderDefault, ViewComponentStyle.CardShape),
    ) {
        // The accent draws as a full-height left rule (mockup A1/B4); the row's
        // intrinsic height makes it stretch to the tallest sibling.
        accent?.let { color ->
            Box(
                modifier = Modifier
                    .width(3.dp)
                    .fillMaxHeight()
                    .background(color),
            )
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .heightIn(min = 1.dp)
                .padding(contentPadding),
            verticalArrangement = Arrangement.spacedBy(6.dp),
            content = content,
        )
    }
}

/** The footer rule the cards share above their link/actions row (mockup A1). */
@Composable
internal fun CardFooter(content: @Composable () -> Unit) {
    val tokens = LocalJarvisTokens.current
    Column(modifier = Modifier.fillMaxWidth()) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(tokens.borderSubtle),
        )
        Box(modifier = Modifier.padding(top = 10.dp)) { content() }
    }
}
