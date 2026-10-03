package com.jarvis.wellbeing.ui.chat

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.viewmodel.compose.viewModel
import com.jarvis.wellbeing.TodayApi
import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.data.cache.AndroidConnectivityMonitor
import com.jarvis.wellbeing.data.cache.CachingConversationThreadSource
import com.jarvis.wellbeing.data.cache.CachingDaySource
import com.jarvis.wellbeing.data.cache.OfflineCacheProvider
import com.jarvis.wellbeing.data.conversation.AttachmentSource
import com.jarvis.wellbeing.data.conversation.ChatViewModel
import com.jarvis.wellbeing.data.conversation.ConversationClient
import com.jarvis.wellbeing.data.conversation.PendingAttachment
import com.jarvis.wellbeing.data.conversation.downscaleFactor
import com.jarvis.wellbeing.data.conversation.sampleSizeFor
import java.io.File
import java.io.FileOutputStream
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Stateful chat entry point: wires a [ChatViewModel] to the paired device token
 * read from `SharedPreferences("jarvis_wellbeing")`, exactly like
 * `TodayApi.java` reads it. The ViewModel survives configuration changes, so a
 * streaming turn keeps running across rotation.
 *
 * It also owns the photo pickers (#137): the camera and gallery each launch
 * through an Activity Result launcher, and a picked image is downscaled into
 * the app cache before it reaches the composer.
 *
 * [onOpenToday] is the shell's navigation seam for the TaskList card's "View in
 * Today →" link (ADR-0030); it defaults to a no-op so a host that has not wired
 * it still renders the card.
 */
@Composable
fun ChatScreen(
    modifier: Modifier = Modifier,
    onOpenToday: () -> Unit = {},
) {
    val context = LocalContext.current
    val client = remember(context) { buildConversationClient(context) }
    val prefs = remember(context) {
        context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
    }
    // ADR-0031: the transcript and opening witness read through the Room cache.
    val connectivity = remember(context) { AndroidConnectivityMonitor(context) }
    val cache = remember(context) { OfflineCacheProvider.get(context) }
    val threadSource = remember(client, cache, connectivity) {
        CachingConversationThreadSource(client, cache, connectivity)
    }
    val daySource = remember(prefs, cache, connectivity) {
        CachingDaySource(
            fetchSlots = { fetchSlots(prefs) },
            cache = cache,
            connectivity = connectivity,
        )
    }
    val serverUrl = remember(prefs) {
        prefs.getString("server_url", "https://jarvis-assist.help").orEmpty()
    }
    val openWebApp = remember(context, serverUrl) {
        { openInBrowser(context, serverUrl) }
    }
    val viewModel: ChatViewModel = viewModel(
        factory = ChatViewModel.factory(
            client = client,
            threadSource = threadSource,
            daySource = { daySource.load() },
            connectivity = connectivity,
        ),
    )
    val state by viewModel.state.collectAsState()
    val scope = rememberCoroutineScope()

    // The camera contract returns a thumbnail bitmap directly, so capture needs
    // no FileProvider wiring (the manifest is outside this ticket's ownership).
    val cameraLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.TakePicturePreview(),
    ) { bitmap ->
        bitmap?.let {
            scope.launch {
                val prepared = withContext(Dispatchers.IO) {
                    runCatching { writeCapture(context, it) }.getOrNull()
                }
                if (prepared == null) {
                    viewModel.onAttachmentFailed(
                        PendingAttachment(uri = ""),
                        "Couldn't use that photo — try another",
                    )
                } else {
                    viewModel.onAttachmentPicked(prepared)
                }
            }
        }
    }
    val galleryLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.PickVisualMedia(),
    ) { uri ->
        uri?.let {
            scope.launch { prepareAndAttach(context, it, viewModel) }
        }
    }

    ChatScreen(
        uiState = state,
        onDraftChange = viewModel::onDraftChange,
        onSend = viewModel::send,
        onStop = viewModel::stop,
        onRetry = viewModel::retry,
        onOpenBell = viewModel::openBell,
        onCloseBell = viewModel::closeBell,
        onApproveSuggestion = viewModel::approveSuggestion,
        onDismissSuggestion = viewModel::dismissSuggestion,
        onUndoAction = viewModel::undoAction,
        onSendPrompt = viewModel::sendPrompt,
        onCompleteTask = viewModel::completeTask,
        onOpenToday = onOpenToday,
        onAcceptPlanBlock = viewModel::acceptPlanBlock,
        onRejectPlanBlock = viewModel::rejectPlanBlock,
        onApproveConfirmation = viewModel::approveConfirmation,
        onCancelConfirmation = viewModel::rejectConfirmation,
        onAcceptJournalFallback = viewModel::acceptJournalFallback,
        onDismissJournalFallback = viewModel::dismissJournalFallback,
        onOpenWebApp = openWebApp,
        onAttachmentSource = { source ->
            when (source) {
                AttachmentSource.Camera -> cameraLauncher.launch(null)
                AttachmentSource.Gallery -> galleryLauncher.launch(
                    PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly),
                )
            }
        },
        onAttachmentCleared = viewModel::onAttachmentCleared,
        modifier = modifier,
    )
}

/**
 * Downscale a gallery-picked image into the app cache and hand it to the
 * ViewModel. A decode failure is surfaced as a recoverable attachment failure
 * rather than dropped, so the composer can prompt for another pick (#137).
 */
private suspend fun prepareAndAttach(
    context: Context,
    uri: Uri,
    viewModel: ChatViewModel,
) {
    val prepared = withContext(Dispatchers.IO) {
        runCatching { downscaleToCache(context, uri) }.getOrNull()
    }
    if (prepared == null) {
        viewModel.onAttachmentFailed(
            PendingAttachment(uri = uri.toString()),
            "Couldn't use that photo — try another",
        )
        return
    }
    viewModel.onAttachmentPicked(prepared)
}

/**
 * Copy a picked gallery image into the cache at a bounded size. If it already
 * fits [maxDimension] we keep the original bytes; otherwise we decode a sampled
 * bitmap and re-encode it as JPEG.
 */
internal suspend fun downscaleToCache(
    context: Context,
    source: Uri,
    maxDimension: Int = MAX_DIMENSION,
): PendingAttachment? = withContext(Dispatchers.IO) {
    runCatching {
        val resolver = context.contentResolver
        val target = cacheFile(context)
        val bounds = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(source)?.use {
            android.graphics.BitmapFactory.decodeStream(it, null, bounds)
        }
        val factor = downscaleFactor(bounds.outWidth, bounds.outHeight, maxDimension)
        if (factor >= 1f) {
            resolver.openInputStream(source)?.use { input ->
                FileOutputStream(target).use { output -> input.copyTo(output) }
            }
        } else {
            val options = android.graphics.BitmapFactory.Options().apply {
                inSampleSize = sampleSizeFor(bounds.outWidth, bounds.outHeight, maxDimension)
            }
            val bitmap = resolver.openInputStream(source)?.use {
                android.graphics.BitmapFactory.decodeStream(it, null, options)
            } ?: return@runCatching null
            writeScaled(bitmap, target, maxDimension)
        }
        PendingAttachment(
            uri = Uri.fromFile(target).toString(),
            contentType = "image/jpeg",
            sizeBytes = target.length(),
        )
    }.getOrNull()
}

/** Encode a captured camera bitmap into the cache at a bounded size (#137). */
internal fun writeCapture(
    context: Context,
    bitmap: Bitmap,
    maxDimension: Int = MAX_DIMENSION,
): PendingAttachment {
    val target = cacheFile(context)
    writeScaled(bitmap, target, maxDimension)
    return PendingAttachment(
        uri = Uri.fromFile(target).toString(),
        contentType = "image/jpeg",
        sizeBytes = target.length(),
    )
}

/** Re-encode [bitmap] to [target] at most [maxDimension] px along its longest edge. */
private fun writeScaled(bitmap: Bitmap, target: File, maxDimension: Int) {
    val scaled = scaleDown(bitmap, maxDimension)
    FileOutputStream(target).use { output ->
        scaled.compress(Bitmap.CompressFormat.JPEG, JPEG_QUALITY, output)
    }
    if (scaled !== bitmap) bitmap.recycle()
}

private fun cacheFile(context: Context): File {
    val dir = File(context.cacheDir, "attachments").apply { mkdirs() }
    return File(dir, "turn-${System.currentTimeMillis()}.jpg")
}

/** Scale a bitmap so its longest edge is at most [maxDimension]; never upscales. */
internal fun scaleDown(bitmap: Bitmap, maxDimension: Int): Bitmap {
    val longest = maxOf(bitmap.width, bitmap.height)
    if (longest <= maxDimension) return bitmap
    val ratio = maxDimension.toFloat() / longest.toFloat()
    val width = (bitmap.width * ratio).toInt().coerceAtLeast(1)
    val height = (bitmap.height * ratio).toInt().coerceAtLeast(1)
    return Bitmap.createScaledBitmap(bitmap, width, height, true)
}

/** Longest edge kept for an uploaded photo (#137: downscale before upload). */
internal const val MAX_DIMENSION = 1600

/** JPEG quality for a downscaled photo; 82 is small without visible banding. */
internal const val JPEG_QUALITY = 82

private fun buildConversationClient(context: Context): ConversationClient {
    // Same SharedPreferences file and keys TodayApi.java reads; the pairing
    // screen (#126) writes them.
    val prefs = context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
    val serverUrl = prefs.getString("server_url", "https://jarvis-assist.help").orEmpty()
    val token = prefs.getString("device_token", "").orEmpty()
    return ConversationClient(baseUrl = serverUrl, deviceToken = token)
}

/** The fallback cards' "Open web app" action, opening the paired server URL. */
private fun openInBrowser(context: Context, url: String) {
    val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    runCatching { context.startActivity(intent) }
}

/**
 * Fetch today's raw slots from the device-today endpoint (mockup A1/B1, ADR-0031).
 * The caching day source owns the fallback, so this only carries bytes.
 */
private suspend fun fetchSlots(prefs: android.content.SharedPreferences): List<TodaySchedule.Slot> =
    withContext(Dispatchers.IO) { TodaySchedule.parse(TodayApi.getToday(prefs)) }
