package com.jarvis.wellbeing.data.conversation

import java.io.File
import java.net.URI
import java.util.Base64

/**
 * An image the user attached to an outgoing turn (#137).
 *
 * [uri] points at the downscaled JPEG the composer copied into the app cache
 * (a `file://` URI); the composer keeps it from pick until the turn is safely
 * sent. [contentType] and [sizeBytes] describe the stored image; [contentType]
 * may be absent for a pick that never reached the cache, and defaults to
 * `image/jpeg` on the wire.
 */
data class PendingAttachment(
    val uri: String,
    val contentType: String? = null,
    val sizeBytes: Long = 0L,
)

/** The wire form of an attached image: MIME type plus raw base64 bytes (#137). */
internal data class TurnAttachmentPayload(
    val mediaType: String,
    val data: String,
)

/**
 * Encode [attachment]'s cached JPEG for the turn request, or null when there is
 * no attachment so a text-only turn stays byte-for-byte unchanged.
 *
 * The composer downscales every pick into the app cache and hands over a
 * `file://` URI, so the bytes are read straight from disk with no Android
 * `ContentResolver` — which keeps this pure and JVM-unit-testable.
 *
 * @throws ConversationException when the cached file cannot be read; the caller
 *   must surface that failure rather than send a turn that drops the image.
 */
internal fun encodeTurnAttachment(attachment: PendingAttachment?): TurnAttachmentPayload? {
    if (attachment == null) return null
    val bytes = try {
        File(URI(attachment.uri)).readBytes()
    } catch (e: Exception) {
        throw ConversationException("Could not read the attached photo: ${e.message}")
    }
    val mediaType = attachment.contentType?.takeIf { it.isNotBlank() } ?: "image/jpeg"
    return TurnAttachmentPayload(
        mediaType = mediaType,
        data = Base64.getEncoder().encodeToString(bytes),
    )
}

/**
 * Positive when [width]×[height] must be scaled down to fit inside a
 * [maxDimension] px box; 1.0 when it already fits. Never upscales, and treats
 * a missing or degenerate size as "no scaling".
 */
internal fun downscaleFactor(width: Int, height: Int, maxDimension: Int): Float {
    if (width <= 0 || height <= 0 || maxDimension <= 0) return 1f
    val longest = maxOf(width, height)
    if (longest <= maxDimension) return 1f
    return maxDimension.toFloat() / longest.toFloat()
}

/**
 * The power-of-two `inSampleSize` that brings an image under [maxDimension] px,
 * used when decoding a picked photo. Always ≥ 1; a degenerate size or bound
 * yields 1, and never returns less than 1 (BitmapFactory rejects 0).
 */
internal fun sampleSizeFor(width: Int, height: Int, maxDimension: Int): Int {
    if (width <= 0 || height <= 0 || maxDimension <= 0) return 1
    var sample = 1
    var longest = maxOf(width, height)
    while (longest / 2 >= maxDimension) {
        sample *= 2
        longest /= 2
    }
    return sample
}

/**
 * Which picker the composer's attachment sheet launched.
 *
 * ATTACH_CAMERA and ATTACH_GALLERY are the two explicit choices in the sheet
 * (mockup composer); the enum keeps the choice a pure value the screen can
 * route without an Android dependency.
 */
enum class AttachmentSource { Camera, Gallery }

/**
 * The attachment state of the composer (#137). Exactly one of these holds at a
 * time, so the affordance, the preview strip, and the send gate read one value.
 */
sealed interface AttachmentSlot {
    /** Nothing picked; the composer shows the attach affordance. */
    data object Empty : AttachmentSlot

    /** A photo is picked and waiting to be sent with the draft. */
    data class Selected(val attachment: PendingAttachment) : AttachmentSlot

    /** A picked photo could not be downscaled; the user can retry with a new one. */
    data class Failed(val attachment: PendingAttachment, val message: String) : AttachmentSlot
}

/** The attachment plus the draft text to resend after a failed turn (#137). */
data class RetryPayload(
    val message: String,
    val attachment: PendingAttachment?,
)
