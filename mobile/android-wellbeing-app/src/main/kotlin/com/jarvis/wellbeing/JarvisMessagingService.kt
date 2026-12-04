package com.jarvis.wellbeing

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

/** Receives FCM alerts and renders them as native notifications with actions. */
class JarvisMessagingService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        super.onNewToken(token)
        Thread {
            try {
                TodayApi.enrollFcm(
                    getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE), token,
                )
            } catch (_: Exception) {
                // Pairing or a later token refresh will retry enrollment.
            }
        }.start()
    }

    override fun onMessageReceived(remoteMessage: RemoteMessage) {
        // A high-priority push (slot_lead / slot_start at a focus block) is one
        // of the moments Android lets the pause watcher start (#557). Before the
        // notification toggles: the pause runs even with push notifications off.
        FocusPauseScheduler.wake(applicationContext)
        // The server's silent wake at the start of a focus window: nothing to show.
        if (remoteMessage.data["kind"] == FOCUS_WINDOW_KIND) return
        val remoteNotification = remoteMessage.notification
        val action = NotificationAction.from(remoteMessage.data)

        if (!notificationEnabled(action.kind)) {
            return
        }

        val title = remoteNotification?.title ?: action.title
        val body = remoteNotification?.body ?: action.body

        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
        ensureChannel(manager)

        val intent = Intent(this, MainActivity::class.java)
        intent.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        intent.data = Uri.parse(launchData(action))
        intent.putExtra(TodayActionReceiver.EXTRA_SLOT_ID, action.slotId)
        intent.putExtra("notification_type", action.type.name)
        // The backend `url` is the authoritative screen; carry both the raw
        // deep-link and the resolved destination so MainActivity can route.
        intent.putExtra(EXTRA_DEEP_LINK, action.url)
        intent.putExtra(EXTRA_DESTINATION, action.destination().name)

        val pendingIntent = PendingIntent.getActivity(
            this,
            action.requestCode("open"),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val builder = Notification.Builder(this, CHANNEL_ID)
            .setContentTitle(if (title.isNullOrEmpty()) "Jarvis" else title)
            .setContentText(body ?: "")
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setAutoCancel(true)
            .setContentIntent(pendingIntent)
        if (action.hasActions()) {
            builder.addAction(
                android.R.drawable.ic_popup_sync,
                "Snooze",
                actionIntent(TodayActionReceiver.ACTION_SNOOZE, action),
            )
            builder.addAction(
                android.R.drawable.ic_menu_close_clear_cancel,
                "Cancel",
                actionIntent(TodayActionReceiver.ACTION_CANCEL, action),
            )
        }
        val notification = builder.build()
        manager.notify(action.notificationTag(), action.notificationId(), notification)
    }

    /**
     * The launch intent's data URI. The backend `url` deep-link (e.g.
     * `/planner?slot_id=…`) is used when present so intents for different
     * destinations are not deduplicated by `FLAG_UPDATE_CURRENT`;
     * otherwise fall back to the tag-based URI the ported code used.
     */
    private fun launchData(action: NotificationAction): String {
        val url = action.url?.trim()
        if (!url.isNullOrEmpty()) {
            return "jarvis://notification" + if (url.startsWith("/")) url else "/$url"
        }
        return "jarvis://notification/" + Uri.encode(action.notificationTag())
    }

    private fun actionIntent(action: String, notificationAction: NotificationAction): PendingIntent {
        val intent = Intent(this, TodayActionReceiver::class.java)
        intent.action = action
        intent.data = Uri.parse(
            "jarvis://notification/" + Uri.encode(notificationAction.notificationTag()) + "/" + action,
        )
        intent.putExtra(TodayActionReceiver.EXTRA_SLOT_ID, notificationAction.slotId)
        return PendingIntent.getBroadcast(
            this,
            notificationAction.requestCode(action),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    /**
     * Reads the More tab's notification toggles and decides whether [kind]
     * should post. Unknown kinds are delivered; mapped categories default to
     * `MoreSettings.Notification.default` when no toggle has been stored yet.
     */
    private fun notificationEnabled(kind: String?): Boolean {
        val prefs = getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
        val enabled = MoreSettings.Notification.entries.associateWith {
            prefs.getBoolean(it.prefKey, it.default)
        }
        return MoreSettings.shouldDeliver(kind, enabled)
    }

    private fun ensureChannel(manager: NotificationManager) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return
        }
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Jarvis alerts",
            NotificationManager.IMPORTANCE_DEFAULT,
        )
        manager.createNotificationChannel(channel)
    }

    companion object {
        private const val CHANNEL_ID = "jarvis_alerts"

        /** Data-only, high-priority push the server sends as a focus window starts (#557). */
        const val FOCUS_WINDOW_KIND = "focus_window"

        const val EXTRA_DEEP_LINK = "deep_link"
        const val EXTRA_DESTINATION = "notification_destination"
    }
}
