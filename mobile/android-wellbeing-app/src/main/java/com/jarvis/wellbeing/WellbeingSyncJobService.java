package com.jarvis.wellbeing;

import android.app.job.JobParameters;
import android.app.job.JobService;
import android.util.Log;

public final class WellbeingSyncJobService extends JobService {
    private static final String TAG = "JarvisWellbeing";

    @Override
    public boolean onStartJob(final JobParameters params) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    WellbeingSync.SyncOutcome outcome =
                            WellbeingSync.performSync(getApplicationContext(), null);
                    Log.i(TAG, outcome.message);
                    if (HealthConnectApi.canReadInBackground(getApplicationContext())) {
                        android.content.SharedPreferences prefs = getSharedPreferences("jarvis_wellbeing", MODE_PRIVATE);
                        HealthConnectApi.Result health = HealthConnectApi.sync(
                                getApplicationContext(),
                                prefs.getString("server_url", "https://jarvis-assist.help"),
                                prefs.getString("device_token", "")
                        );
                        Log.i(TAG, health.message);
                    }
                } catch (Exception e) {
                    Log.w(TAG, "Auto sync failed", e);
                } finally {
                    jobFinished(params, false);
                }
            }
        }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return false;
    }
}
