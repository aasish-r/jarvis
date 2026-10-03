// TODO(#135): port to Kotlin; delete this Java source.
package com.jarvis.wellbeing;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;

import com.google.firebase.messaging.FirebaseMessagingService;
import com.google.firebase.messaging.RemoteMessage;

public final class JarvisMessagingService extends FirebaseMessagingService {
    private static final String CHANNEL_ID = "jarvis_alerts";

    @Override
    public void onNewToken(final String token) {
        super.onNewToken(token);
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    TodayApi.enrollFcm(
                            getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE), token
                    );
                } catch (Exception ignored) {
                    // Pairing or a later token refresh will retry enrollment.
                }
            }
        }).start();
    }

    @Override
    public void onMessageReceived(RemoteMessage remoteMessage) {
        RemoteMessage.Notification remoteNotification = remoteMessage.getNotification();
        NotificationAction action = NotificationAction.from(remoteMessage.getData());
        String title = remoteNotification != null && remoteNotification.getTitle() != null ? remoteNotification.getTitle() : action.title;
        String body = remoteNotification != null && remoteNotification.getBody() != null ? remoteNotification.getBody() : action.body;

        NotificationManager manager =
                (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager == null) {
            return;
        }
        ensureChannel(manager);

        Intent intent = new Intent(this, MainActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        intent.setData(Uri.parse("jarvis://notification/" + Uri.encode(action.notificationTag())));
        intent.putExtra(TodayActionReceiver.EXTRA_SLOT_ID, action.slotId);
        intent.putExtra("notification_type", action.type.name());

        PendingIntent pendingIntent = PendingIntent.getActivity(
                this,
                action.requestCode("open"),
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );

        Notification.Builder builder = new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle(title == null || title.isEmpty() ? "Jarvis" : title)
                .setContentText(body == null ? "" : body)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setAutoCancel(true)
                .setContentIntent(pendingIntent);
        if (action.hasActions()) {
            builder.addAction(android.R.drawable.ic_popup_sync, "Snooze", actionIntent(TodayActionReceiver.ACTION_SNOOZE, action));
            builder.addAction(android.R.drawable.ic_menu_close_clear_cancel, "Cancel", actionIntent(TodayActionReceiver.ACTION_CANCEL, action));
        }
        Notification notification = builder.build();
        manager.notify(action.notificationTag(), action.notificationId(), notification);
    }

    private PendingIntent actionIntent(String action, NotificationAction notificationAction) {
        Intent intent = new Intent(this, TodayActionReceiver.class);
        intent.setAction(action);
        intent.setData(Uri.parse("jarvis://notification/" + Uri.encode(notificationAction.notificationTag()) + "/" + action));
        intent.putExtra(TodayActionReceiver.EXTRA_SLOT_ID, notificationAction.slotId);
        return PendingIntent.getBroadcast(this, notificationAction.requestCode(action), intent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private void ensureChannel(NotificationManager manager) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID,
                "Jarvis alerts",
                NotificationManager.IMPORTANCE_DEFAULT
        );
        manager.createNotificationChannel(channel);
    }
}
