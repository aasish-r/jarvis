package com.jarvis.wellbeing

import java.net.URI

/**
 * Maps the backend's FCM data contract to native destinations.
 *
 * The backend (`app/domains/notifications/channels/fcm.py`) always sends
 * `kind`, `title`, `body`, `url` and — for slot/task notifications — `slot_id`.
 * The `url` is the authoritative deep-link: `/planner?slot_id=…` for
 * `slot_lead`/`slot_start`, `/tasks?task_id=…` for `task_due`/`task_reminder`
 * and `/` for `focus_checkin`. [destination] preserves that intent so a tap
 * opens the right screen instead of always landing on the shell (#139).
 */
class NotificationAction private constructor(
    val type: Type,
    val kind: String?,
    val slotId: String?,
    val title: String?,
    val body: String?,
    val url: String?,
) {
    enum class Type { SLOT, FOCUS_CHECKIN, GENERIC }

    /**
     * The screen a tap should land on, derived from `kind` first (the ported
     * Java code keyed on `kind`) and falling back to the backend `url` path.
     */
    enum class Destination {
        /** The full-screen focus check-in (#131). */
        FOCUS_CHECKIN,

        /** The Today tab, i.e. planner slots and tasks. */
        TODAY,

        /** The assistant conversation. */
        CHAT,

        /**
         * Chat with a seeded coaching check-back (#190). The notification is a
         * transport for a `coaching_check_back` suggestion; no bell-only build
         * posts one yet, but the routing contract is wired here.
         */
        COACHING_CHECK_BACK,

        /**
         * Chat with one bell suggestion opened (#536): a `finance_renewal` push,
         * or any url carrying `?suggestion=<id>`. The id goes to the suggestion
         * open route, like a bell tap.
         */
        OPEN_SUGGESTION,
    }

    fun hasActions(): Boolean = type == Type.SLOT && !slotId.isNullOrEmpty()

    fun notificationTag(): String = (kind ?: "generic") + ":" + (slotId ?: "")

    fun notificationId(): Int = notificationTag().hashCode()

    fun requestCode(action: String): Int = (notificationTag() + ":" + action).hashCode()

    /** Where a tap on this notification should route. */
    fun destination(): Destination = when (type) {
        Type.FOCUS_CHECKIN -> Destination.FOCUS_CHECKIN
        Type.SLOT -> Destination.TODAY
        Type.GENERIC -> destinationForKindOrUrl()
    }

    private fun destinationForKindOrUrl(): Destination = when {
        kind == "coaching_check_back" -> Destination.COACHING_CHECK_BACK
        suggestionId() != null -> Destination.OPEN_SUGGESTION
        kind == "task_due" || kind == "task_reminder" -> Destination.TODAY
        urlPath() == "/tasks" -> Destination.TODAY
        urlPath() == "/planner" -> Destination.TODAY
        urlPath() == "/" -> Destination.CHAT
        else -> Destination.CHAT
    }

    /** The `suggestion` query param of [url] (`/?suggestion=<id>`), or null. */
    fun suggestionId(): String? = suggestionIdFromUrl(url)

    /** The path component of the backend [url], or null when absent/malformed. */
    fun urlPath(): String? {
        val raw = url?.trim().orEmpty()
        if (raw.isEmpty()) {
            return null
        }
        return try {
            val path = URI(raw).path
            path?.takeIf { it.isNotEmpty() }
        } catch (_: Exception) {
            // A path-only deep-link like "/tasks?task_id=…" is still valid.
            raw.substringBefore('?').substringBefore('#').takeIf { it.startsWith("/") }
        }
    }

    companion object {
        /**
         * The `suggestion` query value of a backend deep-link such as
         * `/?suggestion=abc`, URL-decoded; null when absent or blank.
         */
        @JvmStatic
        fun suggestionIdFromUrl(url: String?): String? {
            val query = url?.trim()?.substringBefore('#')?.substringAfter('?', "").orEmpty()
            if (query.isEmpty()) return null
            for (pair in query.split('&')) {
                val key = pair.substringBefore('=')
                if (key != "suggestion") continue
                val value = runCatching {
                    java.net.URLDecoder.decode(pair.substringAfter('=', ""), "UTF-8")
                }.getOrNull()
                return value?.takeIf { it.isNotBlank() }
            }
            return null
        }

        @JvmStatic
        fun from(data: Map<String, String>): NotificationAction {
            val kind = data["kind"]
            val slotId = data["slot_id"]
            val title = data["title"]
            val body = data["body"]
            val url = data["url"]
            if (kind == "focus_checkin") {
                return NotificationAction(Type.FOCUS_CHECKIN, kind, slotId, title, body, url)
            }
            if ((kind == "slot_lead" || kind == "slot_start") && slotId != null) {
                return NotificationAction(Type.SLOT, kind, slotId, title, body, url)
            }
            return NotificationAction(Type.GENERIC, kind, slotId, title, body, url)
        }

        /**
         * Pure resolution of the two string extras the messaging service puts
         * on the launch intent (#139). The explicit destination wins; otherwise
         * the legacy `notification_type` extra keeps focus check-in routing
         * working for notifications posted before this change.
         */
        @JvmStatic
        fun routeDestination(
            destinationExtra: String?,
            typeExtra: String?,
        ): Destination {
            if (destinationExtra != null) {
                return runCatching { Destination.valueOf(destinationExtra) }
                    .getOrDefault(Destination.CHAT)
            }
            if (typeExtra == Type.FOCUS_CHECKIN.name) {
                return Destination.FOCUS_CHECKIN
            }
            return Destination.CHAT
        }
    }
}
