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

    /**
     * The category a backend notification `kind` belongs to, or `null` when the
     * kind is unknown. Unmapped kinds are delivered unconditionally so a new
     * server-side notification type never silently disappears.
     */
    fun categoryForKind(kind: String?): Notification? = when (kind) {
        "focus_checkin" -> Notification.Focus
        "slot_lead", "slot_start" -> Notification.Push
        "task_reminder", "task_due" -> Notification.TaskDue
        else -> null
    }

    /**
     * Pure gating rule: whether a notification of [kind] should post given the
     * persisted [enabled] toggles. Unknown kinds fall through as enabled; a
     * mapped category with no stored value falls back to its [default].
     */
    fun shouldDeliver(kind: String?, enabled: Map<Notification, Boolean>): Boolean {
        val category = categoryForKind(kind) ?: return true
        return enabled[category] ?: category.default
    }
}
