package com.jarvis.wellbeing

/**
 * Android-free pairing rules shared by the More screen and its unit tests.
 */
object Pairing {
    const val CODE_LENGTH = 6

    /** The pairing code is exactly [CODE_LENGTH] alphanumeric characters. */
    fun isValidCode(code: String): Boolean =
        code.length == CODE_LENGTH && code.all { it.isLetterOrDigit() }

    /** The single-line connection summary shown under the Connection card. */
    fun statusSummary(paired: Boolean): String =
        if (paired) "Paired" else "Not paired"

    /** The result of a `POST /api/wellbeing/exchange` attempt. */
    class Outcome private constructor(
        val paired: Boolean,
        val message: String,
        val token: String,
    ) {
        companion object {
            fun success(token: String): Outcome = Outcome(true, "Paired", token)

            fun failure(message: String): Outcome = Outcome(false, message, "")
        }
    }
}
