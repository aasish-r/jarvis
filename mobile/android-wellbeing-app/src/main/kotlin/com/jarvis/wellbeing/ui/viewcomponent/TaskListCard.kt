package com.jarvis.wellbeing.ui.viewcomponent

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.conversation.TaskListItem
import com.jarvis.wellbeing.data.conversation.TaskRowState
import com.jarvis.wellbeing.data.conversation.lifeAreaLabel
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/** How many rows a TaskList card shows before it collapses to "+ N more" (mockup A1). */
internal const val TASK_LIST_VISIBLE_ROWS = 3

/**
 * The TaskList View Component (mockup A1): the web AI card, rows with their
 * life-area chips and tap-to-complete checkboxes, then a gold "View in Today →"
 * link. Interactive rows call [onComplete] and the footer calls [onOpenToday]
 * (ADR-0030).
 */
@Composable
internal fun TaskListCard(
    title: String,
    tasks: List<TaskListItem>,
    rowState: (String) -> TaskRowState,
    onComplete: (String) -> Unit,
    onOpenToday: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val dueLabel = if (tasks.size == 1) "1 task" else "${tasks.size} tasks"
    ViewComponentCard(
        accent = tokens.gold,
        onPaper = true,
        modifier = modifier.testTag("view_task_list"),
    ) {
        ViewComponentEyebrow("$title · $dueLabel")
        if (tasks.isEmpty()) {
            Text(
                text = "No tasks to show.",
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textDim,
            )
        } else {
            val visible = tasks.take(TASK_LIST_VISIBLE_ROWS)
            Column {
                visible.forEachIndexed { index, task ->
                    TaskRow(
                        task = task,
                        state = rowState(task.id),
                        onComplete = { onComplete(task.id) },
                    )
                    if (index != visible.lastIndex) RowDivider()
                }
                val more = tasks.size - visible.size
                if (more > 0) {
                    Text(
                        text = "+ $more more",
                        style = MaterialTheme.typography.labelSmall,
                        color = tokens.textDim,
                        modifier = Modifier.padding(start = 25.dp, top = 7.dp),
                    )
                }
            }
        }
        CardFooter {
            Text(
                text = "View in Today →",
                style = MaterialTheme.typography.labelMedium,
                color = tokens.gold,
                modifier = Modifier
                    .clip(RoundedCornerShape(6.dp))
                    .clickable(role = Role.Button, onClick = onOpenToday)
                    .padding(horizontal = 2.dp, vertical = 2.dp)
                    .testTag("view_task_open_today"),
            )
        }
    }
}

/** The hairline between two card rows (mockup A1's `border-bottom`). */
@Composable
internal fun RowDivider() {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .height(1.dp)
            .background(tokens.borderSubtle),
    )
}

/** One interactive task row: a checkbox, the title, and its life-area chip. */
@Composable
private fun TaskRow(
    task: TaskListItem,
    state: TaskRowState,
    onComplete: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    val done = task.isDone || state == TaskRowState.Completed
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(
                enabled = !done && state != TaskRowState.Completing,
                role = Role.Checkbox,
                onClick = onComplete,
            )
            .padding(vertical = 7.dp)
            .testTag("view_task_row_${task.id}"),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        TaskCheckbox(done = done, busy = state == TaskRowState.Completing)
        Text(
            text = task.title,
            style = MaterialTheme.typography.bodySmall,
            color = if (done) tokens.textDim else tokens.textPrimary,
            textDecoration = if (done) TextDecoration.LineThrough else null,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        lifeAreaLabel(task.lifeArea)?.let { LifeAreaChip(it) }
    }
}

/** The 15 px square checkbox; fills gold once done (mockup A1). */
@Composable
private fun TaskCheckbox(done: Boolean, busy: Boolean) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(4.dp)
    val filled = done || busy
    Box(
        modifier = Modifier
            .size(15.dp)
            .clip(shape)
            .background(if (filled) tokens.gold else tokens.bgCard)
            .then(if (filled) Modifier else Modifier.border(1.5.dp, tokens.borderDefault, shape)),
        contentAlignment = Alignment.Center,
    ) {
        if (done && !busy) {
            Text(
                text = "✓",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.bgCard,
            )
        }
    }
}

/** A work/personal chip, colored from the life-area tokens (mockup A1). */
@Composable
internal fun LifeAreaChip(label: String) {
    val tokens = LocalJarvisTokens.current
    val work = label.equals("Work", ignoreCase = true)
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(5.dp))
            .background(if (work) tokens.lifeWorkBg else tokens.lifePersonalBg)
            .padding(horizontal = 7.dp, vertical = 2.dp),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = if (work) tokens.lifeWorkText else tokens.lifePersonalText,
        )
    }
}
