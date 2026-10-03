package com.jarvis.wellbeing.ui.chat

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.jarvis.wellbeing.R
import com.jarvis.wellbeing.data.conversation.AttachmentSource
import com.jarvis.wellbeing.data.conversation.PendingAttachment
import com.jarvis.wellbeing.data.conversation.sampleSizeFor
import com.jarvis.wellbeing.ui.theme.DangerBg
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import com.jarvis.wellbeing.ui.theme.Scrim
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Corner shape for a photo: a 14 px pill card, matched to the bubbles (A1). */
private val PhotoShape = RoundedCornerShape(14.dp)
/**
 * Decode a content-URI photo to an [ImageBitmap] off the main thread, bounded to
 * [maxDimension] px so a large pick does not exhaust memory in the transcript.
 * Returns null when the provider cannot be read, so the caller renders nothing
 * rather than crashing.
 */
internal suspend fun decodeThumbnail(
    context: android.content.Context,
    uri: String,
    maxDimension: Int = 512,
): ImageBitmap? = withContext(Dispatchers.IO) {
    runCatching {
        val parsed = android.net.Uri.parse(uri)
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(parsed)?.use {
            BitmapFactory.decodeStream(it, null, bounds)
        }
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return@runCatching null
        val options = BitmapFactory.Options().apply {
            inSampleSize = sampleSizeFor(bounds.outWidth, bounds.outHeight, maxDimension)
        }
        context.contentResolver.openInputStream(parsed)?.use { stream ->
            BitmapFactory.decodeStream(stream, null, options)?.asImageBitmap()
        }
    }.getOrNull()
}

/** Decode a photo off the main thread and render it; nothing on failure. */
@Composable
private fun ContentUriImage(
    uri: String,
    contentDescription: String?,
    modifier: Modifier = Modifier,
    maxDimension: Int = 512,
) {
    val context = LocalContext.current
    val bitmap by produceState<ImageBitmap?>(initialValue = null, uri) {
        value = decodeThumbnail(context, uri, maxDimension)
    }
    bitmap?.let {
        Image(
            bitmap = it,
            contentDescription = contentDescription,
            contentScale = ContentScale.Crop,
            modifier = modifier,
        )
    }
}

/**
 * The attachment sheet (#137): camera and gallery, the two sources the mockup
 * composer implies. Styled from `JarvisTheme` tokens, never Material defaults.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AttachmentSheet(
    onPick: (AttachmentSource) -> Unit,
    onClose: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(
        onDismissRequest = onClose,
        sheetState = sheetState,
        containerColor = tokens.bgCard,
        scrimColor = Scrim,
        shape = RoundedCornerShape(topStart = 14.dp, topEnd = 14.dp),
        modifier = modifier.testTag("attachment_sheet"),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp)
                .padding(bottom = 20.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(
                text = "Add a photo",
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
                modifier = Modifier.padding(start = 4.dp, bottom = 6.dp),
            )
            AttachmentSheetRow(
                iconRes = R.drawable.ic_camera,
                label = "Take a photo",
                onClick = { onPick(AttachmentSource.Camera) },
                modifier = Modifier.testTag("attachment_camera"),
            )
            AttachmentSheetRow(
                iconRes = R.drawable.ic_gallery,
                label = "Choose from gallery",
                onClick = { onPick(AttachmentSource.Gallery) },
                modifier = Modifier.testTag("attachment_gallery"),
            )
        }
    }
}

@Composable
private fun AttachmentSheetRow(
    iconRes: Int,
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = modifier
            .fillMaxWidth()
            .clip(JarvisPill)
            .selectable(selected = false, role = Role.Button, onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 13.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Icon(
            painter = painterResource(iconRes),
            contentDescription = null,
            tint = tokens.textMuted,
            modifier = Modifier.size(20.dp),
        )
        Text(
            text = label,
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textPrimary,
        )
    }
}

/**
 * The composer's photo preview strip (#137): the picked image with a dismiss
 * control, sitting above the text field. A failed downscale keeps the row and
 * shows a retry hint, so the failure is recoverable rather than silent.
 */
@Composable
fun AttachmentPreviewRow(
    attachment: PendingAttachment,
    error: String?,
    onClear: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = modifier
            .fillMaxWidth()
            .padding(start = 14.dp, end = 14.dp, top = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Box {
            AttachmentThumbnail(
                attachment = attachment,
                modifier = Modifier.testTag("attachment_preview"),
            )
            ClearButton(
                onClick = onClear,
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(4.dp)
                    .testTag("attachment_clear"),
            )
        }
        if (error != null) {
            Text(
                text = error,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.red,
                modifier = Modifier.testTag("attachment_error"),
            )
        }
    }
}

/** A rounded downscaled thumbnail of a picked photo from its content URI. */
@Composable
fun AttachmentThumbnail(
    attachment: PendingAttachment,
    modifier: Modifier = Modifier,
    size: androidx.compose.ui.unit.Dp = 56.dp,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = modifier
            .size(size)
            .clip(PhotoShape)
            .border(1.dp, tokens.borderSubtle, PhotoShape)
            .background(tokens.bgChip),
    ) {
        ContentUriImage(
            uri = attachment.uri,
            contentDescription = "Attached photo",
            modifier = Modifier.size(size),
            maxDimension = 256,
        )
    }
}

@Composable
private fun ClearButton(onClick: () -> Unit, modifier: Modifier = Modifier) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = modifier
            .size(20.dp)
            .clip(RoundedCornerShape(percent = 50))
            .background(tokens.textPrimary)
            .selectable(selected = false, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = "×",
            style = MaterialTheme.typography.labelSmall,
            color = tokens.bgCard,
        )
    }
}

/** A photo in the transcript (#137), rendered above the user's bubble. */
@Composable
fun TranscriptPhoto(
    attachment: PendingAttachment,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Box(
        modifier = modifier
            .widthIn(max = 220.dp)
            .height(160.dp)
            .clip(PhotoShape)
            .border(1.dp, tokens.borderSubtle, PhotoShape)
            .background(tokens.bgChip)
            .testTag("chat_transcript_photo"),
    ) {
        ContentUriImage(
            uri = attachment.uri,
            contentDescription = "Attached photo",
            modifier = Modifier.fillMaxWidth().height(160.dp),
            maxDimension = 640,
        )
    }
}

/** The error strip shown while a picked photo cannot be prepared (#137). */
@Composable
fun AttachmentFailureRow(
    message: String,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = modifier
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
                .testTag("attachment_failure"),
        )
        Spacer(Modifier.width(12.dp))
        Text(
            text = "Dismiss",
            style = MaterialTheme.typography.labelLarge,
            color = tokens.gold,
            modifier = Modifier
                .clip(JarvisPill)
                .selectable(selected = false, role = Role.Button, onClick = onDismiss)
                .padding(horizontal = 10.dp, vertical = 4.dp),
        )
    }
}

/** The small bordered composer affordance that opens the attachment sheet. */
@Composable
fun ComposerAttachmentButton(onClick: () -> Unit, modifier: Modifier = Modifier) {
    val tokens = LocalJarvisTokens.current
    val circle = RoundedCornerShape(percent = 50)
    Box(
        modifier = modifier
            .size(38.dp)
            .clip(circle)
            .background(Color.Transparent)
            .border(1.dp, tokens.borderDefault, circle)
            .selectable(selected = false, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_attach),
            contentDescription = "Add a photo",
            tint = tokens.textMuted,
            modifier = Modifier.size(18.dp),
        )
    }
}
