package com.jarvis.wellbeing;

import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;

/** Shown by Android's Health Connect permission settings when it asks why access is needed. */
public final class HealthConnectRationaleActivity extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        TextView view = new TextView(this);
        view.setPadding(48, 48, 48, 48);
        view.setText("Jarvis reads periods, steps, and workouts to sync your existing health record. It does not read nutrition data.");
        setContentView(view);
    }
}
