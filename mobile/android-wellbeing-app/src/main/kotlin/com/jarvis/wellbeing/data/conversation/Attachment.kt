package com.jarvis.wellbeing.data.conversation

/**
 * An image the user attached to an outgoing turn (#137).
 *
 * [uri] is a `content://` URI from the camera or gallery picker; the composer
 * keeps it from pick until the turn is safely sent. [contentType] and
 * [sizeBytes] describe the pick so the picker layer can decide whether to
 * downscale before upload; both may be absent when the provider does not
 * report them.
 */
data class PendingAttachment(
    val uri: String,
    val contentType: String? = null,
    val sizeBytes: Long = 0L,
)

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
