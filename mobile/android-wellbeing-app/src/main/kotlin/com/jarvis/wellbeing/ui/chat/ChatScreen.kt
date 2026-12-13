package com.jarvis.wellbeing.ui.chat

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.R
import com.jarvis.wellbeing.data.coaching.DispositionReason
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.conversation.ChatMessage
import com.jarvis.wellbeing.data.conversation.ChatUiState
import com.jarvis.wellbeing.data.conversation.AttachmentSlot
import com.jarvis.wellbeing.data.conversation.AttachmentSource
import com.jarvis.wellbeing.data.conversation.ConversationAction
import com.jarvis.wellbeing.data.conversation.TranscriptFormat
import com.jarvis.wellbeing.data.conversation.ViewComponent
import com.jarvis.wellbeing.ui.coaching.CoachingSeedDispositionCard
import com.jarvis.wellbeing.ui.components.JarvisHeader
import com.jarvis.wellbeing.ui.theme.AccentGoldDark
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.DangerBg
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.TextOncardDark
import com.jarvis.wellbeing.ui.viewcomponent.ViewComponentActions
import com.jarvis.wellbeing.ui.viewcomponent.ViewComponentHost
import java.time.OffsetDateTime

/**
 * Chat is home (mockup A1/B1/B2): a transcript that streams the assistant reply
 * in ~100 ms batches with a gold caret, and a composer pinned above the bottom
 * nav with mic + send affordances. While a turn streams, send flips to stop;
 * a failed turn offers retry with the draft preserved.
 */
@Composable
fun ChatScreen(
    uiState: ChatUiState,
    onDraftChange: (String) -> Unit,
    onSend: () -> Unit,
    onStop: () -> Unit,
    onRetry: () -> Unit,
    badge: String? = null,
    onOpenBell: () -> Unit = {},
    onUndoAction: (String) -> Unit = {},
    onSendPrompt: (String) -> Unit = {},
    onCompleteTask: (componentId: String, taskId: String) -> Unit = { _, _ -> },
    onOpenToday: () -> Unit = {},
    onApproveConfirmation: (String) -> Unit = {},
    onCancelConfirmation: (String) -> Unit = {},
    onAcceptJournalFallback: () -> Unit = {},
    onDismissJournalFallback: () -> Unit = {},
    onOpenWeb: (path: String) -> Unit = {},
    onAttachmentSource: (AttachmentSource) -> Unit = {},
    onAttachmentCleared: () -> Unit = {},
    onSeedConsumed: () -> Unit = {},
    onSeedRejected: (String) -> Unit = {},
    onResolveSeed: (DispositionOutcome, DispositionReason?) -> Unit = { _, _ -> },
    onTalkItThroughSeed: () -> Unit = {},
    onDismissSeedCard: () -> Unit = {},
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val listState = rememberLazyListState()
    val streaming = uiState.streamingText
    var attachmentSheetOpen by remember { mutableStateOf(false) }
    val composerFocus = remember { FocusRequester() }
    val viewActions = ViewComponentActions(
        onCompleteTask = onCompleteTask,
        onOpenToday = onOpenToday,
        onApproveConfirmation = onApproveConfirmation,
        onCancelConfirmation = onCancelConfirmation,
        onSummaryMessage = { text ->
            // Fill the composer, never send: the user reads it and decides.
            onDraftChange(text)
            composerFocus.requestFocus()
        },
        onOpenWeb = onOpenWeb,
    )

    // Follow the tail as the reply grows; keyed on the visible text length so a
    // new batch scrolls into view.
    val tailKey = uiState.messages.size + (streaming?.length ?: 0)
    LaunchedEffect(tailKey) {
        val last = listState.layoutInfo.totalItemsCount - 1
        if (last >= 0) listState.animateScrollToItem(last)
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .background(tokens.bgPage)
            .imePadding()
            .testTag("screen_chat"),
    ) {
        ChatHeader(
            badge = badge,
            onBellClick = onOpenBell,
        )
        LazyColumn(
            state = listState,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            item(key = "opening") { OpeningState(uiState.opening) }
            val rows = transcriptRows(uiState.messages)
            items(rows, key = { it.message.id }) { row ->
                if (row.showDivider) {
                    DayDivider(
                        label = row.dividerLabel ?: "",
                        modifier = Modifier.testTag("chat_day_divider"),
                    )
                }
                MessageBubble(
                    message = row.message,
                    undoingActionId = uiState.undoingActionId,
                    uiState = uiState,
                    actions = viewActions,
                    onUndo = onUndoAction,
                )
            }
            if (streaming != null || uiState.thinking) {
                item(key = "live") {
                    StreamingBubble(
                        text = streaming.orEmpty(),
                        thinking = uiState.thinking,
                        views = uiState.streamingViews,
                        uiState = uiState,
                        actions = viewActions,
                    )
                }
            }
            // The native resolve card sits under the seeded check-back (#190).
            // It is shown for as long as the seed is open, including while the
            // server confirms the write.
            uiState.seedCard?.let { card ->
                item(key = "seed_card") {
                    CoachingSeedDispositionCard(
                        card = card,
                        onResolve = onResolveSeed,
                        onTalkItThrough = onTalkItThroughSeed,
                        onLater = onDismissSeedCard,
                    )
                }
            }
        }

        // A quiet line about the seed: the hold notice while a turn streams, or
        // the failure line when the check-back could not be opened.
        uiState.seedNotice?.let { message ->
            SeedNoticeRow(message)
        }

        uiState.error?.let { message ->
            ErrorRow(
                message = message,
                canRetry = uiState.retryMessage != null,
                onRetry = onRetry,
            )
        }

        // Read-only offline cache (ADR-0031): a quiet inline line, not an error
        // — the transcript and day are still readable, but sending needs network.
        if (uiState.offline) {
            OfflineRow()
        }

        // The no-loss fallback (#138): after a turn that matched no Capability,
        // preserve the input and offer to save it as a journal entry.
        uiState.journalFallback?.takeIf { it.isVisible }?.let { fallback ->
            JournalFallbackCard(
                fallback = fallback,
                onAccept = onAcceptJournalFallback,
                onDismiss = onDismissJournalFallback,
            )
        }

        if (uiState.prompts.isNotEmpty()) {
            PromptRow(prompts = uiState.prompts, enabled = !uiState.isStreaming, onPrompt = onSendPrompt)
        }

        // The picked photo rides above the field so its state is visible while
        // the draft is typed (#137); a failed downscale keeps it for a retry.
        when (val attachment = uiState.attachment) {
            is AttachmentSlot.Selected -> AttachmentPreviewRow(
                attachment = attachment.attachment,
                error = null,
                onClear = onAttachmentCleared,
            )
            is AttachmentSlot.Failed -> AttachmentPreviewRow(
                attachment = attachment.attachment,
                error = attachment.message,
                onClear = onAttachmentCleared,
            )
            AttachmentSlot.Empty -> Unit
        }

        Composer(
            uiState = uiState,
            onDraftChange = onDraftChange,
            focusRequester = composerFocus,
            onSend = onSend,
            onStop = onStop,
            onOpenAttachments = { attachmentSheetOpen = true },
        )
    }

    if (attachmentSheetOpen) {
        AttachmentSheet(
            onPick = { source ->
                attachmentSheetOpen = false
                // The camera/gallery launch lives in the stateful host; the
                // screen only names the source (#137).
                onAttachmentSource(source)
            },
            onClose = { attachmentSheetOpen = false },
        )
    }
}

/** One transcript row: a message plus whether a day divider sits above it. */
internal data class TranscriptRow(
    val message: ChatMessage,
    val showDivider: Boolean,
    val dividerLabel: String?,
)

/**
 * Present messages in order with day dividers inserted when the calendar day
 * changes (mockup A1/B1). Pure so the screen's grouping is testable.
 */
internal fun transcriptRows(
    messages: List<ChatMessage>,
    now: OffsetDateTime = OffsetDateTime.now(),
): List<TranscriptRow> {
    var previous: OffsetDateTime? = null
    return messages.map { message ->
        val createdAt = message.createdAt
        val showDivider = createdAt != null &&
            TranscriptFormat.needsDayDivider(createdAt, previous)
        createdAt?.let { previous = it }
        TranscriptRow(
            message = message,
            showDivider = showDivider,
            dividerLabel = createdAt
                ?.takeIf { showDivider }
                ?.let { TranscriptFormat.dayDividerLabel(it, now) },
        )
    }
}

/** The chat header: the flight shell's shared header with the Jarvis wordmark. */
@Composable
private fun ChatHeader(badge: String?, onBellClick: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    JarvisHeader(badge = badge, onBellClick = onBellClick) {
        Text(
            text = "Jarvis",
            style = MaterialTheme.typography.headlineMedium,
            color = tokens.textPrimary,
        )
    }
}

/**
 * The opening witness block (mockup A1): date eyebrow, greeting, narration, and
 * affirmation, sourced from today's data. With no day to witness it keeps the
 * greeting and "Ask me anything." empty state (mockup B1).
 */
@Composable
private fun OpeningState(opening: TranscriptFormat.OpeningWitness?) {
    val tokens = LocalJarvisTokens.current
    Column(modifier = Modifier.padding(top = 8.dp, start = 6.dp, end = 6.dp, bottom = 4.dp)) {
        Text(
            text = (opening?.eyebrow ?: "JARVIS").uppercase(),
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textDim,
        )
        Spacer(Modifier.height(7.dp))
        Text(
            text = opening?.greeting ?: "Good evening.",
            style = MaterialTheme.typography.headlineMedium,
            color = tokens.textPrimary,
            modifier = Modifier.testTag("chat_greeting"),
        )
        opening?.narration?.let { narration ->
            Spacer(Modifier.height(8.dp))
            Text(
                text = narration,
                style = MaterialTheme.typography.headlineSmall,
                color = tokens.textSecondary,
                modifier = Modifier.testTag("chat_narration"),
            )
        }
        opening?.affirmation?.let { affirmation ->
            Spacer(Modifier.height(7.dp))
            Text(
                text = affirmation,
                style = MaterialTheme.typography.bodyLarge,
                color = tokens.textMuted,
                fontStyle = FontStyle.Italic,
                modifier = Modifier.testTag("chat_affirmation"),
            )
        }
        if (opening == null || opening.narration == null) {
            Spacer(Modifier.height(16.dp))
            Text(
                text = "Ask me anything.",
                style = MaterialTheme.typography.bodyLarge,
                color = tokens.textDim,
                fontStyle = FontStyle.Italic,
                modifier = Modifier.testTag("chat_empty_state"),
            )
        }
    }
}

/** A hairline day divider with a centered label (mockup A1: "Today · 6:42 pm"). */
@Composable
private fun DayDivider(label: String, modifier: Modifier = Modifier) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Divider()
        Text(
            text = label.uppercase(),
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textDim,
            modifier = Modifier.padding(horizontal = 10.dp),
        )
        Divider()
    }
}

@Composable
private fun androidx.compose.foundation.layout.RowScope.Divider() {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = Modifier
            .weight(1f)
            .height(1.dp)
            .background(tokens.borderSubtle),
    )
}

/** Corner shape for a user bubble: 14 px pill with a 4 px tail bottom-right. */
private val UserBubbleShape = RoundedCornerShape(
    topStart = 14.dp,
    topEnd = 14.dp,
    bottomEnd = 4.dp,
    bottomStart = 14.dp,
)

/** Corner shape for an assistant bubble: 4 px tail bottom-left. */
private val AssistantBubbleShape = RoundedCornerShape(
    topStart = 14.dp,
    topEnd = 14.dp,
    bottomEnd = 14.dp,
    bottomStart = 4.dp,
)

/** One transcript bubble: dark for you, white card for Jarvis (mockup A1). */
@Composable
private fun MessageBubble(
    message: ChatMessage,
    undoingActionId: String?,
    uiState: ChatUiState,
    actions: ViewComponentActions,
    onUndo: (String) -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    val user = message.role == ChatMessage.Role.User
    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = if (user) Alignment.End else Alignment.Start,
    ) {
        // A user photo renders above its bubble, right-aligned with it (#137).
        if (user && message.attachment != null) {
            TranscriptPhoto(
                attachment = message.attachment,
                modifier = Modifier.padding(bottom = 6.dp),
            )
        }
        Text(
            text = message.text,
            style = MaterialTheme.typography.bodyMedium,
            color = if (user) TextOncardDark else tokens.textPrimary,
            modifier = Modifier
                .widthIn(max = 320.dp)
                .clip(if (user) UserBubbleShape else AssistantBubbleShape)
                .background(if (user) BgButtonPrimary else tokens.bgCard)
                .then(
                    if (user) {
                        Modifier
                    } else {
                        Modifier.border(1.dp, tokens.borderSubtle, AssistantBubbleShape)
                    },
                )
                .padding(horizontal = 14.dp, vertical = 9.dp),
        )
        // View Components sit under the assistant bubble (mockup A1/B4/B5):
        // the task list and confirmation natively, everything else as a summary card.
        if (!user && message.viewComponents.isNotEmpty()) {
            Column(
                modifier = Modifier.padding(top = 8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                message.viewComponents.forEach { component ->
                    ViewComponentHost(
                        component = component,
                        messageId = message.id,
                        uiState = uiState,
                        actions = actions,
                    )
                }
            }
        }
        // Actions sit under the assistant bubble: a working undo chip for a
        // reversible write, a quiet applied status otherwise (mockup A1/B3).
        if (message.actions.isNotEmpty()) {
            Row(
                modifier = Modifier
                    .padding(top = 8.dp, start = 4.dp)
                    .testTag("chat_action_row"),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                message.actions.forEach { action ->
                    ActionChip(
                        action = action,
                        busy = undoingActionId == action.id,
                        onUndo = onUndo,
                    )
                }
            }
        }
    }
}

/** An undoable action's ghost chip, or its quiet applied status (mockup A1/B3). */
@Composable
private fun ActionChip(action: ConversationAction, busy: Boolean, onUndo: (String) -> Unit) {
    val tokens = LocalJarvisTokens.current
    if (action.undoable) {
        Text(
            text = TranscriptFormat.undoLabel(action),
            style = MaterialTheme.typography.labelLarge,
            color = tokens.textMuted,
            modifier = Modifier
                .clip(MaterialTheme.shapes.medium)
                .border(1.dp, tokens.borderDefault, MaterialTheme.shapes.medium)
                .selectable(
                    selected = false,
                    enabled = !busy,
                    role = Role.Button,
                    onClick = { onUndo(action.id) },
                )
                .padding(horizontal = 12.dp, vertical = 6.dp)
                .testTag("chat_undo_action"),
        )
    } else {
        Text(
            text = TranscriptFormat.appliedLabel(action),
            style = MaterialTheme.typography.labelMedium,
            color = tokens.textDim,
            modifier = Modifier.testTag("chat_action_applied"),
        )
    }
}

/** The quick-action prompt chips above the composer (mockup C2). */
@Composable
private fun PromptRow(
    prompts: List<String>,
    enabled: Boolean,
    onPrompt: (String) -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(tokens.bgCard)
            .horizontalScroll(rememberScrollState())
            .padding(start = 14.dp, end = 14.dp, top = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        prompts.forEachIndexed { index, prompt ->
            val highlighted = index == 0
            Text(
                text = prompt,
                style = MaterialTheme.typography.bodySmall,
                color = if (highlighted) AccentGoldDark else tokens.textMuted,
                modifier = Modifier
                    .clip(JarvisPill)
                    .background(if (highlighted) tokens.goldPale else tokens.bgCard)
                    .border(1.dp, if (highlighted) tokens.borderFocus else tokens.borderDefault, JarvisPill)
                    .selectable(
                        selected = false,
                        enabled = enabled,
                        role = Role.Button,
                        onClick = { onPrompt(prompt) },
                    )
                    .padding(horizontal = 13.dp, vertical = 6.dp)
                    .testTag("chat_prompt_chip"),
            )
        }
    }
}

/**
 * The in-flight assistant bubble. Shows "Thinking…" until the first token, then
 * the batch text with a blinking gold caret (mockup B2).
 */
@Composable
private fun StreamingBubble(
    text: String,
    thinking: Boolean,
    views: List<ViewComponent>,
    uiState: ChatUiState,
    actions: ViewComponentActions,
) {
    val tokens = LocalJarvisTokens.current
    val caretVisible by rememberInfiniteTransition(label = "caret").animateFloat(
        initialValue = 1f,
        targetValue = 0f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 500),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "caretAlpha",
    )
    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = Alignment.Start,
    ) {
        Box(
            modifier = Modifier
                .widthIn(max = 320.dp)
                .clip(AssistantBubbleShape)
                .background(tokens.bgCard)
                .border(1.dp, tokens.borderSubtle, AssistantBubbleShape)
                .padding(horizontal = 14.dp, vertical = 9.dp)
                .testTag("chat_streaming_bubble"),
        ) {
            if (thinking && text.isEmpty()) {
                Text(
                    text = "Thinking…",
                    style = MaterialTheme.typography.bodyMedium,
                    color = tokens.textDim,
                    fontStyle = FontStyle.Italic,
                    modifier = Modifier.testTag("chat_thinking"),
                )
            } else {
                Text(
                    text = AnnotatedString.Builder().apply {
                        append(text)
                        withStyle(
                            SpanStyle(
                                color = tokens.gold.copy(alpha = if (caretVisible > 0.5f) 1f else 0f),
                            ),
                        ) {
                            append("▌")
                        }
                    }.toAnnotatedString(),
                    style = MaterialTheme.typography.bodyMedium,
                    color = tokens.textPrimary,
                )
            }
        }
        // View Components land mid-turn (the `view` event precedes `done`), so
        // the core cards appear beside the streaming reply (ADR-0030).
        if (views.isNotEmpty()) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                views.forEach { component ->
                    ViewComponentHost(
                        component = component,
                        messageId = "live",
                        uiState = uiState,
                        actions = actions,
                    )
                }
            }
        }
    }
}

/** A quiet line about the seeded check-back; never red, never a retry button. */
@Composable
private fun SeedNoticeRow(message: String) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = message,
            style = MaterialTheme.typography.bodySmall,
            color = tokens.textMuted,
            fontStyle = FontStyle.Italic,
            modifier = Modifier.testTag("chat_seed_notice"),
        )
    }
}

/** A quiet inline notice shown when the device is offline (ADR-0031). */
@Composable
private fun OfflineRow() {    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(tokens.bgPage)
            .padding(horizontal = 16.dp, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = "Offline — showing your last messages. Reconnect to send.",
            style = MaterialTheme.typography.bodySmall,
            color = tokens.textMuted,
            fontStyle = FontStyle.Italic,
            modifier = Modifier.testTag("chat_offline_notice"),
        )
    }
}

/** A recoverable-failure row above the composer (draft is preserved). */
@Composable
private fun ErrorRow(message: String, canRetry: Boolean, onRetry: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(DangerBg)
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(
            text = message,
            style = MaterialTheme.typography.bodySmall,
            color = tokens.red,
            modifier = Modifier
                .weight(1f)
                .testTag("chat_error"),
        )
        if (canRetry) {
            Spacer(Modifier.width(12.dp))
            Text(
                text = "Retry",
                style = MaterialTheme.typography.labelLarge,
                color = tokens.gold,
                modifier = Modifier
                    .clip(JarvisPill)
                    .selectable(selected = false, role = Role.Button, onClick = onRetry)
                    .padding(horizontal = 10.dp, vertical = 4.dp)
                    .testTag("chat_retry"),
            )
        }
    }
}

/** The pinned composer: attach, pill text field, mic, and send/stop (A1/B2). */
@Composable
private fun Composer(
    uiState: ChatUiState,
    onDraftChange: (String) -> Unit,
    focusRequester: FocusRequester,
    onSend: () -> Unit,
    onStop: () -> Unit,
    onOpenAttachments: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    val keyboard = LocalSoftwareKeyboardController.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(tokens.bgCard)
            .padding(start = 14.dp, end = 14.dp, top = 9.dp, bottom = 11.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        ComposerAttachmentButton(
            onClick = onOpenAttachments,
            modifier = Modifier.testTag("chat_attach"),
        )
        Spacer(Modifier.width(8.dp))
        TextField(
            value = uiState.draft,
            onValueChange = onDraftChange,
            modifier = Modifier
                .weight(1f)
                .focusRequester(focusRequester)
                .testTag("chat_composer"),
            placeholder = {
                Text(
                    text = "Message Jarvis…",
                    style = MaterialTheme.typography.bodyMedium,
                    color = tokens.textDim,
                )
            },
            textStyle = MaterialTheme.typography.bodyMedium,
            singleLine = false,
            maxLines = 4,
            shape = JarvisPill,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
            keyboardActions = KeyboardActions(onSend = {
                if (uiState.canSend) {
                    keyboard?.hide()
                    onSend()
                }
            }),
            colors = TextFieldDefaults.colors(
                focusedContainerColor = tokens.bgPage,
                unfocusedContainerColor = tokens.bgPage,
                disabledContainerColor = tokens.bgPage,
                focusedIndicatorColor = Color.Transparent,
                unfocusedIndicatorColor = Color.Transparent,
                disabledIndicatorColor = Color.Transparent,
                cursorColor = tokens.gold,
                focusedTextColor = tokens.textPrimary,
                unfocusedTextColor = tokens.textPrimary,
            ),
        )
        Spacer(Modifier.width(8.dp))
        ComposerIconButton(
            iconRes = R.drawable.ic_mic,
            contentDescription = "Voice input",
            enabled = false,
            container = Color.Transparent,
            tint = tokens.textMuted,
            bordered = true,
            onClick = {},
        )
        Spacer(Modifier.width(8.dp))
        if (uiState.isStreaming) {
            ComposerIconButton(
                iconRes = R.drawable.ic_stop,
                contentDescription = "Stop",
                enabled = true,
                container = BgButtonPrimary,
                tint = TextOncardDark,
                bordered = false,
                modifier = Modifier.testTag("chat_stop"),
                onClick = onStop,
            )
        } else {
            ComposerIconButton(
                iconRes = R.drawable.ic_send,
                contentDescription = "Send",
                enabled = uiState.canSend,
                container = if (uiState.canSend) BgButtonPrimary else tokens.bgChip,
                tint = if (uiState.canSend) TextOncardDark else tokens.textDisabled,
                bordered = false,
                modifier = Modifier.testTag("chat_send"),
                onClick = onSend,
            )
        }
    }
}

@Composable
private fun ComposerIconButton(
    iconRes: Int,
    contentDescription: String,
    enabled: Boolean,
    container: Color,
    tint: Color,
    bordered: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val circle = RoundedCornerShape(percent = 50)
    Box(
        modifier = modifier
            .size(38.dp)
            .clip(circle)
            .background(container)
            .then(
                if (bordered) Modifier.border(1.dp, tokens.borderDefault, circle) else Modifier,
            )
            .selectable(selected = false, role = Role.Button, enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(iconRes),
            contentDescription = contentDescription,
            tint = tint,
            modifier = Modifier.size(if (iconRes == R.drawable.ic_stop) 13.dp else 18.dp),
        )
    }
}
