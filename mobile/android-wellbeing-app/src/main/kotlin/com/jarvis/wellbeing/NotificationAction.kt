package com.jarvis.wellbeing

/** Maps the backend's FCM data contract to native destinations. */
class NotificationAction private constructor(
    val type: Type,
    val kind: String?,
    val slotId: String?,
    val title: String?,
    val body: String?,
) {
    enum class Type { SLOT, FOCUS_CHECKIN, GENERIC }

    fun hasActions(): Boolean = type == Type.SLOT && !slotId.isNullOrEmpty()

    fun notificationTag(): String = (kind ?: "generic") + ":" + (slotId ?: "")

    fun notificationId(): Int = notificationTag().hashCode()

    fun requestCode(action: String): Int = (notificationTag() + ":" + action).hashCode()

    companion object {
        @JvmStatic
        fun from(data: Map<String, String>): NotificationAction {
            val kind = data["kind"]
            val slotId = data["slot_id"]
            val title = data["title"]
            val body = data["body"]
            if (kind == "focus_checkin") {
                return NotificationAction(Type.FOCUS_CHECKIN, kind, slotId, title, body)
            }
            if ((kind == "slot_lead" || kind == "slot_start") && slotId != null) {
                return NotificationAction(Type.SLOT, kind, slotId, title, body)
            }
            return NotificationAction(Type.GENERIC, kind, slotId, title, body)
        }
    }
}
