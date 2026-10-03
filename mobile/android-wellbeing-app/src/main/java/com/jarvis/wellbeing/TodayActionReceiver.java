// TODO(#135): port to Kotlin; delete this Java source.
package com.jarvis.wellbeing;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public final class TodayActionReceiver extends BroadcastReceiver {
    public static final String ACTION_SNOOZE = "com.jarvis.wellbeing.SNOOZE_SLOT";
    public static final String ACTION_CANCEL = "com.jarvis.wellbeing.CANCEL_SLOT";
    public static final String EXTRA_SLOT_ID = "slot_id";

    @Override
    public void onReceive(final Context context, final Intent intent) {
        final PendingResult pending = goAsync();
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    String slotId = intent.getStringExtra(EXTRA_SLOT_ID);
                    if (ACTION_SNOOZE.equals(intent.getAction())) {
                        TodayApi.snooze(context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE), slotId);
                    } else if (ACTION_CANCEL.equals(intent.getAction())) {
                        TodayApi.cancel(context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE), slotId);
                    }
                } catch (Exception ignored) {
                    // A stale notification is harmless; the next Today refresh shows server state.
                } finally {
                    pending.finish();
                }
            }
        }).start();
    }
}
