package com.jarvis.wellbeing.ui.viewcomponent

import com.jarvis.wellbeing.ui.theme.AccentGoldFill
import com.jarvis.wellbeing.ui.theme.AccentUmber
import com.jarvis.wellbeing.ui.theme.BgRail
import com.jarvis.wellbeing.ui.theme.TextMuted
import com.jarvis.wellbeing.ui.theme.TextPrimary
import com.jarvis.wellbeing.ui.theme.TextSecondary
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.jarvis.wellbeing.data.conversation.SummaryAction
import com.jarvis.wellbeing.data.conversation.ViewSummary

// Mock "Weight trend" colours (final-PhoneChat). Private until the theme owns them.
// Look A tokens (ui/theme/Color.kt).
private val Rail = BgRail
private val InkMuted = TextMuted
private val Ink = TextPrimary
private val InkSecondary = TextSecondary
private val Umber = AccentUmber
private val Gold = AccentGoldFill

/**
 * The card for every View Component without a native renderer (ADR-0030):
 * the server's title, an optional figure with sparkline, one line, and up to
 * three text actions (message into the composer, or open the web app).
 */
@Composable
internal fun SummaryCard(
    summary: ViewSummary,
    onMessage: (String) -> Unit,
    onOpen: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .background(Rail, RoundedCornerShape(12.dp))
            .padding(start = 16.dp, top = 8.dp, end = 8.dp, bottom = 4.dp)
            .testTag("view_summary"),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = summary.title,
                    color = InkMuted,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                summary.figure?.let {
                    Text(
                        text = it,
                        color = Ink,
                        fontSize = 28.sp,
                        fontWeight = FontWeight.Medium,
                        modifier = Modifier.testTag("view_summary_figure"),
                    )
                }
            }
            summary.sparkline?.takeIf { it.size >= 2 }?.let { Sparkline(it) }
        }
        summary.line?.let {
            Text(
                text = it,
                color = InkSecondary,
                fontSize = 16.sp,
                modifier = Modifier
                    .padding(top = 4.dp, end = 8.dp)
                    .testTag("view_summary_line"),
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            summary.actions.forEachIndexed { index, action ->
                SummaryActionButton(action, index) {
                    if (action.kind == SummaryAction.KIND_MESSAGE) onMessage(action.target)
                    else onOpen(action.target)
                }
            }
        }
    }
}

@Composable
private fun SummaryActionButton(action: SummaryAction, index: Int, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .heightIn(min = 48.dp)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 8.dp)
            .testTag("view_summary_action_$index"),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = action.label,
            color = Umber,
            fontSize = 16.sp,
            fontWeight = FontWeight.Medium,
        )
    }
}

@Composable
private fun Sparkline(values: List<Double>) {
    Canvas(modifier = Modifier.size(width = 96.dp, height = 36.dp).testTag("view_summary_sparkline")) {
        val min = values.min()
        val range = (values.max() - min).takeIf { it > 0.0 } ?: 1.0
        val stepX = size.width / (values.size - 1)
        fun point(i: Int) = Offset(
            x = i * stepX,
            y = (size.height * (1.0 - (values[i] - min) / range)).toFloat(),
        )
        val line = Path().apply {
            moveTo(point(0).x, point(0).y)
            for (i in 1 until values.size) lineTo(point(i).x, point(i).y)
        }
        val fill = Path().apply {
            addPath(line)
            lineTo(size.width, size.height)
            lineTo(0f, size.height)
            close()
        }
        drawPath(fill, Gold.copy(alpha = 0.25f))
        drawPath(line, Umber, style = Stroke(width = 2.dp.toPx(), cap = StrokeCap.Round))
    }
}
