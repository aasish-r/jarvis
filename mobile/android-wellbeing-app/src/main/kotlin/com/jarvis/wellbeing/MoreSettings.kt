package com.jarvis.wellbeing

/**
 * Android-free notification preference rules for the More screen. The toggles
 * persist locally in `SharedPreferences("jarvis_wellbeing")`; no server call is
 * made, so the values stay valid when the device is offline or unpaired.
 */
object MoreSettings {
    const val PREF_PUSH_NOTIFICATIONS = "notifications_push"
    const val PREF_FOCUS_REMINDERS = "notifications_focus"
    const val PREF_TASK_DUE_ALERTS = "notifications_tasks"

    /** The three toggles, in the order the mockup renders them. */
    enum class Notification(val label: String, val prefKey: String, val default: Boolean) {
        Push("Push notifications", PREF_PUSH_NOTIFICATIONS, true),
        Focus("Focus reminders", PREF_FOCUS_REMINDERS, true),
        TaskDue("Task due alerts", PREF_TASK_DUE_ALERTS, false),
    }

    fun defaults(): Map<Notification, Boolean> =
        Notification.entries.associateWith { it.default }
}
