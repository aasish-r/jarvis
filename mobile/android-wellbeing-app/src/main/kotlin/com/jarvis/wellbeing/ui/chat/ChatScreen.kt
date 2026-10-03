package com.jarvis.wellbeing.ui.chat

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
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
import com.jarvis.wellbeing.data.conversation.ChatMessage
import com.jarvis.wellbeing.data.conversation.ChatUiState
import com.jarvis.wellbeing.ui.bell.BellAffordance
import com.jarvis.wellbeing.ui.bell.PendingSuggestionsSheet
import com.jarvis.wellbeing.ui.theme.BgButtonPrimary
import com.jarvis.wellbeing.ui.theme.DangerBg
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.TextOncardDark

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
    onOpenBell: () -> Unit = {},
    onCloseBell: () -> Unit = {},
    onApproveSuggestion: (String) -> Unit = {},
    onDismissSuggestion: (String) -> Unit = {},
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val listState = rememberLazyListState()
    val streaming = uiState.streamingText
    val nowMillis = System.currentTimeMillis()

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
            badge = uiState.badge,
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
            item { OpeningState() }
            items(uiState.messages, key = { it.id }) { message ->
                MessageBubble(message)
            }
            if (streaming != null || uiState.thinking) {
                item(key = "live") {
                    StreamingBubble(text = streaming.orEmpty(), thinking = uiState.thinking)
                }
            }
        }

        uiState.error?.let { message ->
            ErrorRow(
                message = message,
                canRetry = uiState.retryMessage != null,
                onRetry = onRetry,
            )
        }

        Composer(
            uiState = uiState,
            onDraftChange = onDraftChange,
            onSend = onSend,
            onStop = onStop,
        )
    }

    if (uiState.bellOpen) {
        PendingSuggestionsSheet(
            suggestions = uiState.pendingSuggestions,
            nowMillis = nowMillis,
            resolving = uiState.resolving,
            onApprove = onApproveSuggestion,
            onDismiss = onDismissSuggestion,
            onClose = onCloseBell,
        )
    }
}

/** The chat header: the Jarvis wordmark and the bell with its count (mockup C3). */
@Composable
private fun ChatHeader(badge: String?, onBellClick: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(start = 22.dp, end = 22.dp, top = 8.dp, bottom = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(
            text = "Jarvis",
            style = MaterialTheme.typography.headlineMedium,
            color = tokens.textPrimary,
        )
        BellAffordance(badge = badge, onClick = onBellClick)
    }
}

/** The empty-chat greeting (mockup B1: "Jarvis speaks first"). */
@Composable
private fun OpeningState() {
    val tokens = LocalJarvisTokens.current
    Column(modifier = Modifier.padding(top = 8.dp, bottom = 4.dp)) {
        Text(
            text = "JARVIS",
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textDim,
        )
        Spacer(Modifier.height(7.dp))
        Text(
            text = "Good evening.",
            style = MaterialTheme.typography.headlineMedium,
            color = tokens.textPrimary,
        )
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
private fun MessageBubble(message: ChatMessage) {
    val tokens = LocalJarvisTokens.current
    val user = message.role == ChatMessage.Role.User
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (user) Arrangement.End else Arrangement.Start,
    ) {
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
    }
}

/**
 * The in-flight assistant bubble. Shows "Thinking…" until the first token, then
 * the batch text with a blinking gold caret (mockup B2).
 */
@Composable
private fun StreamingBubble(text: String, thinking: Boolean) {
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
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Start) {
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

/** The pinned composer: pill text field, mic, and send/stop (mockup A1/B2). */
@Composable
private fun Composer(
    uiState: ChatUiState,
    onDraftChange: (String) -> Unit,
    onSend: () -> Unit,
    onStop: () -> Unit,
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
        TextField(
            value = uiState.draft,
            onValueChange = onDraftChange,
            modifier = Modifier
                .weight(1f)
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
