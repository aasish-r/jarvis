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
        intent.data = Uri.parse("jarvis://notification/" + Uri.encode(action.notificationTag()))
        intent.putExtra(TodayActionReceiver.EXTRA_SLOT_ID, action.slotId)
        intent.putExtra("notification_type", action.type.name)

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
    }
}
