package com.jarvis.wellbeing.ui.viewcomponent

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.data.conversation.DayPlan
import com.jarvis.wellbeing.data.conversation.PlanBlockState
import com.jarvis.wellbeing.data.conversation.PlannedBlock
import com.jarvis.wellbeing.data.conversation.humanizeBlockType
import com.jarvis.wellbeing.data.conversation.lifeAreaLabel
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens

/**
 * The Planner View Component (ADR-0030): the proposed day plan as block rows,
 * each with its time, label, life-area chip, and Accept/Reject controls that
 * resolve to a quiet Accepted/Rejected status. Accepting creates the slot
 * through the Planner action; rejecting is a local decision (mirrors the web's
 * `DayPlanView`).
 *
 * The `planner.dayPlan` chat component is legacy — the server no longer emits
 * it, so a card in a restored transcript is read-only. Its blocks render
 * "Already applied" ([PlanBlockState.Applied]) with no Accept/Reject controls,
 * because a fresh process cannot prove which blocks were already written and a
 * second Accept would create a duplicate slot. The live Planner screen is a
 * different surface.
 */
@Composable
internal fun PlannerCard(
    title: String,
    plan: DayPlan,
    blockState: (Int) -> PlanBlockState,
    onAccept: (Int) -> Unit,
    onReject: (Int) -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val count = plan.blocks.size
    val dueLabel = if (count == 1) "1 block" else "$count blocks"
    ViewComponentCard(
        accent = tokens.gold,
        onPaper = true,
        modifier = modifier.testTag("view_planner"),
    ) {
        ViewComponentEyebrow("$title · $dueLabel")
        plan.planSummary?.let { summary ->
            Text(
                text = summary,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textSecondary,
            )
        }
        if (plan.blocks.isEmpty()) {
            Text(
                text = "I couldn't find anything to schedule today.",
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textDim,
            )
        } else {
            if (plan.blocks.indices.any { blockState(it) == PlanBlockState.Applied }) {
                Text(
                    text = "Restored from an earlier conversation — this plan is read-only. " +
                        "Manage it in the Planner.",
                    style = MaterialTheme.typography.labelSmall,
                    color = tokens.textDim,
                    modifier = Modifier.testTag("view_planner_restored"),
                )
            }
            Column {
                plan.blocks.forEachIndexed { index, block ->
                    PlanBlockRow(
                        index = index,
                        label = plan.labelFor(block),
                        block = block,
                        state = blockState(index),
                        onAccept = { onAccept(index) },
                        onReject = { onReject(index) },
                    )
                    if (index != plan.blocks.lastIndex) RowDivider()
                }
            }
        }
    }
}

@Composable
private fun PlanBlockRow(
    index: Int,
    label: String,
    block: PlannedBlock,
    state: PlanBlockState,
    onAccept: () -> Unit,
    onReject: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 7.dp)
            .testTag("view_planner_block_$index"),
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = block.startsAt,
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
                modifier = Modifier.padding(end = 8.dp),
            )
            Text(
                text = label,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textPrimary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            lifeAreaLabel(block.lifeArea)?.let { LifeAreaChip(it) }
        }
        block.reasoning?.let { reasoning ->
            Text(
                text = reasoning,
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
            )
        }
        when (state) {
            PlanBlockState.Pending -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PlannerButton(
                    label = "Accept",
                    filled = true,
                    onClick = onAccept,
                    testTag = "view_planner_accept_$index",
                )
                PlannerButton(
                    label = "Reject",
                    filled = false,
                    onClick = onReject,
                    testTag = "view_planner_reject_$index",
                )
            }
            PlanBlockState.Accepting -> Text(
                text = "Accepting…",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
            )
            PlanBlockState.Accepted -> Text(
                text = "Accepted",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textMuted,
                modifier = Modifier.testTag("view_planner_accepted_$index"),
            )
            PlanBlockState.Rejected -> Text(
                text = "Rejected",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
                modifier = Modifier.testTag("view_planner_rejected_$index"),
            )
            PlanBlockState.Applied -> Text(
                text = "Already applied",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textMuted,
                modifier = Modifier.testTag("view_planner_applied_$index"),
            )
        }
        // The block type chip, shown beside the humanized type like the web.
        Text(
            text = humanizeBlockType(block.blockType),
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textDim,
        )
    }
}

/** A small planner action button; `filled` is the gold Accept (mockup B4). */
@Composable
private fun PlannerButton(
    label: String,
    filled: Boolean,
    onClick: () -> Unit,
    testTag: String,
) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(6.dp)
    val base = Modifier
        .clip(shape)
        .then(
            if (filled) {
                Modifier.background(tokens.gold)
            } else {
                Modifier.border(1.dp, tokens.borderDefault, shape)
            },
        )
        .clickable(role = Role.Button, onClick = onClick)
        .padding(horizontal = 12.dp, vertical = 5.dp)
        .testTag(testTag)
    Box(modifier = base, contentAlignment = Alignment.Center) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            color = if (filled) tokens.bgCard else tokens.textMuted,
        )
    }
}
